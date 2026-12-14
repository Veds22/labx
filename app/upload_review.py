"""Streamlit tab: upload a text PDF, review every extracted value, then confirm and save."""

from __future__ import annotations

import math
import sqlite3
import tempfile
from datetime import date
from pathlib import Path

import streamlit as st

from labx import config, db
from labx.classify import classify_value, is_plausible
from labx.config import TEST_IDS
from labx.extraction.pipeline import run_extraction
from labx.models import ExtractedReport, Result
from labx.normalize import is_canonical_unit, row_issues

STATE_KEY = "upload_outcome"


def rows_from_report(report: ExtractedReport) -> list[dict]:
    """Build editable review rows from an extracted report."""
    return [
        {
            "keep": True,
            "test_id": row.test_id or "",
            "raw_name": row.raw_name,
            "value": row.value,
            "unit": row.unit or "",
            "ref_low": row.ref_low,
            "ref_high": row.ref_high,
            "check": "; ".join(row_issues(row)),
        }
        for row in report.results
    ]


def _num(value: object) -> float | None:
    """Convert an editor cell to a float, treating blanks and NaN as missing."""
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return None
    return float(value)


def confirm_rows(rows: list[dict], allow_odd: bool) -> tuple[list[Result], list[str]]:
    """Validate the reviewed rows and return classified results plus any blocking errors."""
    results: list[Result] = []
    errors: list[str] = []
    seen: set[str] = set()
    odd: list[str] = []
    for row in rows:
        if not row.get("keep"):
            continue
        name = row.get("raw_name") or row.get("test_id") or "row"
        test_id = row.get("test_id") or ""
        value = _num(row.get("value"))
        if test_id not in TEST_IDS:
            errors.append(f"{name}: choose which test this is, or untick Keep.")
            continue
        if value is None or value < 0:
            errors.append(f"{name}: enter a value, or untick Keep.")
            continue
        if test_id in seen:
            errors.append(f"{name}: {test_id} appears more than once.")
            continue
        seen.add(test_id)
        unit = row.get("unit") or None
        low, high = _num(row.get("ref_low")), _num(row.get("ref_high"))
        if (unit is None or is_canonical_unit(test_id, unit)) and not is_plausible(test_id, value):
            odd.append(name)
        tier = classify_value(test_id, value, low, high)
        results.append(
            Result(
                test_id=test_id, value=value, unit=unit, ref_low=low, ref_high=high,
                tier=tier, confirmed=True,
            )
        )  # fmt: skip
    if not results and not errors:
        errors.append("Keep at least one row.")
    if odd and not allow_odd:
        errors.append(
            f"These values look implausible: {', '.join(odd)}. Check or tick the override."
        )
    return results, errors


def _run_upload(data: bytes) -> None:
    """Write the upload to a temp file, run the pipeline, and keep the outcome in the session."""
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as handle:
        handle.write(data)
        path = Path(handle.name)
    try:
        st.session_state[STATE_KEY] = run_extraction(path)
    finally:
        path.unlink(missing_ok=True)


def _review(conn: sqlite3.Connection, member_id: int) -> None:
    """Show the review form for the extracted report and save on confirm."""
    outcome = st.session_state[STATE_KEY]
    if outcome.error:
        st.error(outcome.error)
        return
    report = outcome.report
    st.subheader("Review before saving")
    st.caption("Nothing is saved until you confirm. Rows marked in Check need a second look.")
    c1, c2 = st.columns(2)
    report_date = c1.date_input(
        "Report date", value=report.report_date or date.today(), max_value=date.today()
    )
    lab_name = c2.text_input("Lab name (optional)", value=report.lab_name or "")
    if report.report_date is None:
        st.warning("No report date was found. Check the date above.")
    edited = st.data_editor(
        rows_from_report(report),
        hide_index=True,
        num_rows="fixed",
        column_config={
            "keep": st.column_config.CheckboxColumn("Keep"),
            "test_id": st.column_config.SelectboxColumn("Test", options=["", *TEST_IDS]),
            "raw_name": st.column_config.TextColumn("As printed", disabled=True),
            "value": st.column_config.NumberColumn("Value", min_value=0.0),
            "unit": st.column_config.TextColumn("Unit"),
            "ref_low": st.column_config.NumberColumn("Range low", min_value=0.0),
            "ref_high": st.column_config.NumberColumn("Range high", min_value=0.0),
            "check": st.column_config.TextColumn("Check", disabled=True),
        },
        key="upload_editor",
    )
    allow_odd = st.checkbox("Save even if a value looks implausible", key="upload_allow_odd")
    if st.button("Confirm and save", type="primary"):
        rows = edited.to_dict("records") if hasattr(edited, "to_dict") else list(edited)
        results, errors = confirm_rows(rows, allow_odd)
        for message in errors:
            st.error(message)
        if not errors:
            db.add_report(conn, member_id, report_date, lab_name.strip() or None, "pdf", results)
            st.session_state.pop(STATE_KEY, None)
            st.session_state["flash"] = f"Saved {len(results)} results from the PDF."
            st.rerun()
    with st.expander("How this was extracted"):
        st.caption(" → ".join(outcome.trace))


def upload_tab(conn: sqlite3.Connection, member_id: int) -> None:
    """Render the upload tab: consent, file picker, extraction, review and save."""
    st.caption("Text PDFs only. Scans and photos are not supported yet.")
    consent = st.checkbox(
        "I understand the report text is sent to Groq to read the values",
        key="upload_consent",
        disabled=not config.groq_api_key(),
        help="Needs GROQ_API_KEY. You can always enter values by hand instead.",
    )
    if not config.groq_api_key():
        st.info("No GROQ_API_KEY found, so PDF reading is off. Use manual entry instead.")
    uploaded = st.file_uploader("Report PDF", type=["pdf"], disabled=not consent)
    if uploaded is not None:
        too_big = uploaded.size > config.UPLOAD_MAX_MB * 1024 * 1024
        if too_big:
            st.error(f"That file is over {config.UPLOAD_MAX_MB} MB.")
        elif st.button("Read report"):
            with st.spinner("Reading the report..."):
                _run_upload(uploaded.getvalue())
    if STATE_KEY in st.session_state:
        _review(conn, member_id)
