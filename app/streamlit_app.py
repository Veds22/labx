"""Streamlit UI: family profiles, manual entry, and saved reports with triage tiers."""

from __future__ import annotations

import sqlite3
from datetime import date

import streamlit as st

from agent_chat import chat_tab
from charts import trends_tab
from labx import db
from labx.classify import classify_value, is_plausible
from labx.config import TEST_IDS
from labx.kb.loader import load_entries
from labx.models import FamilyMember, Result, Tier
from upload_review import upload_tab

DISCLAIMER = "Informational only. Not a diagnosis. Talk to your doctor about your results."
RELATIONS = ["Self", "Spouse", "Parent", "Child", "Sibling", "Other"]
SEX_OPTIONS = ["", "Female", "Male", "Other"]


@st.cache_data
def kb_entries() -> dict[str, dict]:
    """Load the KB once per server run."""
    return load_entries()


def flash(message: str) -> None:
    """Queue a success message to show after the next rerun."""
    st.session_state["flash"] = message


def show_flash() -> None:
    """Display and clear any queued success message."""
    message = st.session_state.pop("flash", None)
    if message:
        st.success(message)


def _g(number: float | None) -> str:
    """Format an optional number compactly, using '?' when missing."""
    return "?" if number is None else f"{number:g}"


def results_rows(results: list[Result]) -> list[dict]:
    """Build display rows for results in the standard test order."""
    kb = kb_entries()
    ordered = sorted(results, key=lambda r: TEST_IDS.index(r.test_id))
    return [
        {
            "Test": kb.get(r.test_id, {}).get("canonical_name", r.test_id),
            "Value": r.value,
            "Unit": r.unit or "",
            "Range on report": f"{_g(r.ref_low)} – {_g(r.ref_high)}",
            "Tier": r.tier.value if r.tier else "",
        }
        for r in ordered
    ]


def show_results(results: list[Result]) -> None:
    """Render a results table, flagging results whose range was unusable."""
    st.dataframe(results_rows(results), hide_index=True)
    if any(r.tier == Tier.UNKNOWN_RANGE for r in results):
        st.warning("Some results have no usable range. Enter the range printed on your report.")


def sidebar_family(conn: sqlite3.Connection) -> int | None:
    """Render add/select/delete controls and return the selected member id."""
    st.sidebar.header("Family")
    with st.sidebar.form("add_member", clear_on_submit=True):
        name = st.text_input("Name")
        relation = st.selectbox("Relation", RELATIONS)
        sex = st.selectbox("Sex (optional)", SEX_OPTIONS)
        dob = st.date_input(
            "Date of birth (optional)",
            value=None,
            min_value=date(1900, 1, 1),
            max_value=date.today(),
        )
        if st.form_submit_button("Add person"):
            if not name.strip():
                st.error("Name is required.")
            else:
                member = FamilyMember(name=name, relation=relation, sex=sex or None, dob=dob)
                db.add_member(conn, member)
                flash(f"Added {name.strip()}.")
                st.rerun()

    members = {m.id: m for m in db.list_members(conn)}
    if not members:
        return None

    def label(member_id: int) -> str:
        """Format a member for the selector."""
        m = members[member_id]
        return f"{m.name} ({m.relation})" if m.relation else m.name

    member_id = st.sidebar.selectbox("Person", list(members), format_func=label)
    with st.sidebar.expander("Delete this person"):
        st.caption("Deletes the person and all of their reports.")
        confirm = st.checkbox("I understand", key=f"confirm_del_member_{member_id}")
        if st.button("Delete person", disabled=not confirm):
            db.delete_member(conn, member_id)
            flash("Person and their reports deleted.")
            st.rerun()
    return member_id


def manual_entry_form(conn: sqlite3.Connection, member_id: int) -> None:
    """Render the manual entry form, then classify and save on submit."""
    kb = kb_entries()
    rows: dict[str, tuple] = {}
    with st.form("manual_entry"):
        c1, c2 = st.columns(2)
        report_date = c1.date_input("Report date", value=date.today(), max_value=date.today())
        lab_name = c2.text_input("Lab name (optional)")
        st.caption("Enter each value with the reference range printed on your report.")
        header = st.columns([2, 1, 1, 1, 1])
        for col, title in zip(
            header, ["Test", "Value", "Unit", "Range low", "Range high"], strict=True
        ):
            col.caption(title)
        for test_id in TEST_IDS:
            entry = kb.get(test_id, {})
            cols = st.columns([2, 1, 1, 1, 1])
            cols[0].markdown(f"**{entry.get('canonical_name', test_id)}**")
            value = cols[1].number_input(
                "Value", value=None, min_value=0.0, step=0.1,
                key=f"v_{test_id}", label_visibility="collapsed",
            )  # fmt: skip
            unit = cols[2].selectbox(
                "Unit", entry.get("unit_variants") or [""],
                key=f"u_{test_id}", label_visibility="collapsed",
            )  # fmt: skip
            low = cols[3].number_input(
                "Range low", value=None, min_value=0.0, step=0.1,
                key=f"lo_{test_id}", label_visibility="collapsed",
            )  # fmt: skip
            high = cols[4].number_input(
                "Range high", value=None, min_value=0.0, step=0.1,
                key=f"hi_{test_id}", label_visibility="collapsed",
            )  # fmt: skip
            rows[test_id] = (value, unit, low, high)
        allow_odd = st.checkbox("Save even if a value looks implausible")
        submitted = st.form_submit_button("Save report")

    if submitted:
        save_manual_report(conn, member_id, report_date, lab_name, rows, allow_odd)


def save_manual_report(
    conn: sqlite3.Connection,
    member_id: int,
    report_date: date,
    lab_name: str,
    rows: dict[str, tuple],
    allow_odd: bool,
) -> None:
    """Classify entered values with rules, validate, and save the report."""
    results: list[Result] = []
    odd: list[str] = []
    for test_id, (value, unit, low, high) in rows.items():
        if value is None:
            continue
        if not is_plausible(test_id, value):
            odd.append(kb_entries().get(test_id, {}).get("canonical_name", test_id))
        tier = classify_value(test_id, value, low, high)
        results.append(
            Result(
                test_id=test_id, value=value, unit=unit or None, ref_low=low,
                ref_high=high, tier=tier, confirmed=True,
            )
        )  # fmt: skip
    if not results:
        st.error("Enter at least one value.")
    elif odd and not allow_odd:
        st.error(
            f"These values look implausible: {', '.join(odd)}. Check them or tick the override."
        )
    else:
        db.add_report(conn, member_id, report_date, lab_name.strip() or None, "manual", results)
        st.success("Report saved.")
        show_results(results)


def saved_reports(conn: sqlite3.Connection, member_id: int) -> None:
    """List a member's saved reports with results and a delete option."""
    reports = db.list_reports(conn, member_id)
    if not reports:
        st.info("No reports yet.")
        return
    for report in reports:
        title = (
            f"{report['report_date']} · {report['lab_name'] or 'Lab not set'} · "
            f"{report['source']} · {report['n_results']} results"
        )
        with st.expander(title):
            show_results(db.get_report_results(conn, report["id"]))
            confirm = st.checkbox("Confirm delete", key=f"confirm_del_report_{report['id']}")
            if st.button("Delete report", key=f"del_report_{report['id']}", disabled=not confirm):
                db.delete_report(conn, report["id"])
                flash("Report deleted.")
                st.rerun()


def main() -> None:
    """Render the labx app."""
    st.set_page_config(page_title="labx: Lab Report Explainer", layout="wide")
    st.title("labx: Lab Report Explainer")
    st.caption(DISCLAIMER)
    conn = db.connect()
    try:
        db.init_db(conn)
        show_flash()
        member_id = sidebar_family(conn)
        if member_id is None:
            st.info("Add a family member in the sidebar to begin.")
            return
        tab_upload, tab_add, tab_reports, tab_trends, tab_ask = st.tabs(
            ["Upload PDF", "Add report (manual)", "Saved reports", "Trends", "Ask"]
        )
        with tab_upload:
            upload_tab(conn, member_id)
        with tab_add:
            manual_entry_form(conn, member_id)
        with tab_reports:
            saved_reports(conn, member_id)
        with tab_trends:
            trends_tab(conn, member_id)
        with tab_ask:
            chat_tab(conn, member_id)
    finally:
        conn.close()


main()
