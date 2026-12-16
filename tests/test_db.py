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


def test_legacy_members_migrate_to_default_family(tmp_path):
    """Existing flat member databases gain a default family without losing people."""
    import sqlite3

    conn = sqlite3.connect(tmp_path / "legacy.db")
    conn.row_factory = sqlite3.Row
    conn.execute(
        "CREATE TABLE family_member ("
        "id INTEGER PRIMARY KEY, name TEXT NOT NULL, relation TEXT, sex TEXT, dob TEXT)"
    )
    conn.execute(
        "INSERT INTO family_member (name, relation) VALUES ('Asha', 'Self')"
    )
    conn.commit()

    db.init_db(conn)

    families = db.list_families(conn)
    assert len(families) == 1
    assert families[0]["name"] == "My family"
    assert families[0]["n_members"] == 1
    assert [member.name for member in db.list_family_members(conn, families[0]["id"])] == ["Asha"]

    db.init_db(conn)
    assert len(db.list_families(conn)) == 1
    conn.close()


def test_delete_family_cascades_through_member_data(conn):
    """Deleting a family removes its members, reports, results and chat history."""
    family_id = db.create_family(conn, "Ravi family")
    member_id = db.add_member(conn, FamilyMember(name="Ravi"), family_id=family_id)
    db.add_report(conn, member_id, date(2026, 1, 1), None, "manual", [_row()])
    chat_id = db.create_chat(conn, member_id, "ALT")
    db.add_message(conn, chat_id, "user", "Show my ALT")
    db.set_chat_summary(conn, chat_id, "ALT summary", 1)
    db.set_memory(conn, member_id, "ALT notes")

    db.delete_family(conn, family_id)

    for table in ("family_member", "report", "result", "chat", "chat_message", "chat_summary",
                  "member_memory"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
