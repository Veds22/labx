"""Tests for all-report routing and the insights tool."""

from datetime import date

from labx import db
from labx.classify import classify_value
from labx.kb.loader import load_entries
from labx.models import FamilyMember, Result
from labx.planner import parse_question
from labx.tools import ToolContext, insights, latest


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
