"""Tests for the clinician summary: content, safety wording, and the empty case."""

from datetime import date

from labx import db
from labx.classify import classify_value
from labx.clinician import build_summary
from labx.kb.loader import load_entries
from labx.models import FamilyMember, Result
from labx.safety import check_generated_text


def _member_with_reports():
    """Build an in-memory DB with two ALT reports and return (conn, member)."""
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
    return conn, FamilyMember(id=mid, name="Asha")


def test_summary_has_all_reports_and_is_safe():
    """The summary lists both reports, the movement, and passes the safety checker."""
    conn, member = _member_with_reports()
    text = build_summary(conn, member, load_entries())
    assert "Saved reports: 2" in text and "toward its range" in text
    assert "2026-01-10" in text and "2026-10-20" in text and "1 of 2" in text
    assert check_generated_text(text) == []


def test_summary_without_reports():
    """A person with no reports gets a short, honest page."""
    conn = db.connect(":memory:")
    db.init_db(conn)
    mid = db.add_member(conn, FamilyMember(name="Ravi"))
    text = build_summary(conn, FamilyMember(id=mid, name="Ravi"), load_entries())
    assert "No saved results yet." in text
