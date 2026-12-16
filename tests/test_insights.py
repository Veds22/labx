"""Tests for all-report routing and the insights tool."""

from datetime import date

from labx import db
from labx.classify import classify_value
from labx.explain import render_body
from labx.graph import ask_agent
from labx.kb.loader import load_entries
from labx.models import FamilyMember, Result
from labx.planner import parse_question
from labx.tools import ToolContext, insights, latest, ranked, units


def _conn_with_two_reports():
    """Build an in-memory DB with two ALT reports for one member."""
    conn = db.connect(":memory:")
    db.init_db(conn)
    mid = db.add_member(conn, FamilyMember(name="Asha"))
    for day, value in ((date(2026, 1, 10), 78), (date(2026, 10, 20), 36)):
        row = Result(
            test_id="alt",
            value=value,
            unit="U/L",
            ref_low=0,
            ref_high=40,
            tier=classify_value("alt", value, 0, 40),
            confirmed=True,
        )
        db.add_report(conn, mid, day, "Lab", "manual", [row])
    return conn, mid


def test_insights_moves_toward_range():
    """ALT 78 -> 36 against 0-40 is reported as moving toward the range."""
    conn, mid = _conn_with_two_reports()
    fact = insights(ToolContext(conn, mid, load_entries()))
    row = fact["rows"][0]
    assert fact["n_reports"] == 2 and row["movement"] == "toward"
    assert row["n_out_of_range"] == 1 and row["min"] == 36 and row["max"] == 78


def test_latest_reports_total_count():
    """latest() tells the renderer how many reports exist."""
    conn, mid = _conn_with_two_reports()
    assert latest(ToolContext(conn, mid, load_entries()), "alt")["n_reports"] == 2


def test_plural_results_route_to_trend():
    """'my ALT results' (plural) uses all reports, not just the latest."""
    assert parse_question("What are my ALT results?", load_entries(), [], 1).intents == ["trend"]


def test_all_reports_without_test_routes_to_insights():
    """A whole-history question with no test named goes to insights."""
    parsed = parse_question("How is the patient doing across all reports?", load_entries(), [], 1)
    assert parsed.intents == ["insights"]


def test_ranked_results_do_not_compare_different_units():
    """Rank high AST results within each unit without combining unit labels."""
    conn = db.connect(":memory:")
    db.init_db(conn)
    mid = db.add_member(conn, FamilyMember(name="Ravi"))
    reports = [
        (date(2026, 2, 2), 120, "IU/L"),
        (date(2026, 5, 18), 90, "U/L"),
        (date(2026, 8, 9), 66, "U/L"),
        (date(2026, 11, 12), 28, "U/L"),
        (date(2026, 11, 23), 41, "IU/L"),
    ]
    for day, value, unit in reports:
        result = Result(
            test_id="ast",
            value=value,
            unit=unit,
            ref_low=0,
            ref_high=40,
            tier=classify_value("ast", value, 0, 40),
            confirmed=True,
        )
        db.add_report(conn, mid, day, "Lab", "manual", [result])

    fact = ranked(ToolContext(conn, mid, load_entries()), "ast")
    answer = render_body([fact])

    assert "- 2nd-highest: 41 IU/L on 2026-11-23" in answer
    assert "- 2nd-highest: 66 U/L on 2026-08-09" in answer
    assert "Results with different unit labels are not compared." in answer

    reply = ask_agent(conn, mid, "second highest recorded AST value")
    assert reply.steps == ["ranked(ast)"]
    assert "2nd-highest: 66 U/L" in reply.text


def test_units_question_returns_recognized_labels():
    """A general unit question answers from the supported unit metadata."""
    conn, mid = _conn_with_two_reports()

    reply = ask_agent(conn, mid, "What are the units used?")
    assert reply.kind == "answer"
    assert reply.steps == ["units()"]
    assert "Alanine aminotransferase: U/L, IU/L" in reply.text
    assert "Albumin: g/dL, g/L" in reply.text

    alt_only = render_body([units(ToolContext(conn, mid, load_entries()), "alt")])
    assert "Alanine aminotransferase: U/L, IU/L" in alt_only
    assert "Albumin:" not in alt_only
