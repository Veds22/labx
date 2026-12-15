"""Tests for members, reports, results and history."""

from datetime import date

import pytest

from labx import db
from labx.models import FamilyMember, Result, Tier


def _row(value=30, confirmed=True):
    """Build one ALT result."""
    return Result(test_id="alt", value=value, unit="U/L", ref_low=0, ref_high=40,
                  tier=Tier.NORMAL, confirmed=confirmed)  # fmt: skip


@pytest.fixture
def conn():
    """In-memory database."""
    c = db.connect(":memory:")
    db.init_db(c)
    return c


def test_unconfirmed_results_are_refused(conn):
    """Nothing is saved unless the user confirmed it."""
    mid = db.add_member(conn, FamilyMember(name="Asha"))
    with pytest.raises(ValueError):
        db.add_report(conn, mid, date(2026, 1, 1), None, "manual", [_row(confirmed=False)])


def test_history_is_ordered_with_own_range(conn):
    """History is by date and keeps each report's stored range."""
    mid = db.add_member(conn, FamilyMember(name="Asha"))
    db.add_report(conn, mid, date(2026, 5, 1), "B", "manual", [_row(50)])
    db.add_report(conn, mid, date(2026, 1, 1), "A", "manual", [_row(30)])
    history = db.get_history(conn, mid, "alt")
    assert [h["value"] for h in history] == [30, 50] and history[0]["ref_high"] == 40


def test_delete_report_and_member_cascade(conn):
    """Deleting a report or a member removes dependent rows."""
    mid = db.add_member(conn, FamilyMember(name="Asha"))
    rid = db.add_report(conn, mid, date(2026, 1, 1), None, "pdf", [_row()])
    db.delete_report(conn, rid)
    assert db.list_reports(conn, mid) == []
    db.add_report(conn, mid, date(2026, 2, 1), None, "pdf", [_row()])
    db.delete_member(conn, mid)
    assert db.list_members(conn) == []
    assert conn.execute("SELECT COUNT(*) FROM result").fetchone()[0] == 0
