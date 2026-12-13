"""Tests for SQLite storage: CRUD, cascades, confirmation guard and history."""

import sqlite3
from datetime import date

import pytest

from labx import db
from labx.models import FamilyMember, Result, Tier


@pytest.fixture
def conn():
    """Provide an in-memory database with the schema created."""
    connection = db.connect(":memory:")
    db.init_db(connection)
    yield connection
    connection.close()


def make_result(test_id="alt", value=55.0, low=0.0, high=40.0, tier=Tier.MILD, confirmed=True):
    """Build a Result with sensible defaults."""
    return Result(
        test_id=test_id, value=value, unit="U/L", ref_low=low, ref_high=high,
        tier=tier, confirmed=confirmed,
    )  # fmt: skip


def count(conn, table):
    """Return the row count of a table."""
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_foreign_keys_enabled(conn) -> None:
    """Connections enforce foreign keys so cascades work."""
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_member_roundtrip(conn) -> None:
    """A member can be added and listed with its dob intact."""
    member_id = db.add_member(conn, FamilyMember(name="  Asha ", relation="Parent", dob=date(1970, 5, 2)))
    [member] = db.list_members(conn)
    assert member.id == member_id
    assert member.name == "Asha"
    assert member.dob == date(1970, 5, 2)


def test_blank_name_rejected(conn) -> None:
    """A member needs a non-blank name."""
    with pytest.raises(ValueError):
        db.add_member(conn, FamilyMember(name="   "))


def test_report_roundtrip(conn) -> None:
    """Saved results come back with their own range and tier."""
    member_id = db.add_member(conn, FamilyMember(name="Asha"))
    report_id = db.add_report(
        conn, member_id, date(2026, 3, 1), "Lab A", "manual",
        [make_result(), make_result("albumin", 3.0, 3.5, 5.0, Tier.MILD)],
    )  # fmt: skip
    [report] = db.list_reports(conn, member_id)
    assert report["id"] == report_id
    assert report["n_results"] == 2
    results = db.get_report_results(conn, report_id)
    assert {r.test_id for r in results} == {"alt", "albumin"}
    assert all(r.confirmed and r.tier == Tier.MILD for r in results)


@pytest.mark.parametrize(
    "bad",
    [
        make_result(confirmed=False),
        make_result(tier=None),
        make_result(test_id="not_a_test"),
    ],
)
def test_invalid_results_rejected(conn, bad) -> None:
    """Unconfirmed, unclassified or unknown-test results are never saved."""
    member_id = db.add_member(conn, FamilyMember(name="Asha"))
    with pytest.raises(ValueError):
        db.add_report(conn, member_id, date(2026, 3, 1), None, "manual", [bad])
    assert count(conn, "report") == 0


def test_bad_source_and_empty_results_rejected(conn) -> None:
    """Only pdf/manual sources and non-empty reports are accepted."""
    member_id = db.add_member(conn, FamilyMember(name="Asha"))
    with pytest.raises(ValueError):
        db.add_report(conn, member_id, date(2026, 3, 1), None, "fax", [make_result()])
    with pytest.raises(ValueError):
        db.add_report(conn, member_id, date(2026, 3, 1), None, "manual", [])


def test_duplicate_test_in_report_rejected_and_rolled_back(conn) -> None:
    """A test may appear once per report, and a failed save leaves nothing behind."""
    member_id = db.add_member(conn, FamilyMember(name="Asha"))
    with pytest.raises(sqlite3.IntegrityError):
        db.add_report(
            conn, member_id, date(2026, 3, 1), None, "manual", [make_result(), make_result()]
        )
    assert count(conn, "report") == 0
    assert count(conn, "result") == 0


def test_unknown_member_rejected(conn) -> None:
    """Reports must belong to an existing member."""
    with pytest.raises(sqlite3.IntegrityError):
        db.add_report(conn, 999, date(2026, 3, 1), None, "manual", [make_result()])


def test_delete_member_cascades(conn) -> None:
    """Deleting a member removes their reports and results but not others'."""
    keep = db.add_member(conn, FamilyMember(name="Keep"))
    gone = db.add_member(conn, FamilyMember(name="Gone"))
    db.add_report(conn, keep, date(2026, 3, 1), None, "manual", [make_result()])
    db.add_report(conn, gone, date(2026, 3, 1), None, "manual", [make_result()])
    db.delete_member(conn, gone)
    assert [m.name for m in db.list_members(conn)] == ["Keep"]
    assert count(conn, "report") == 1
    assert count(conn, "result") == 1


def test_delete_report_keeps_member(conn) -> None:
    """Deleting a report removes its results and keeps the person."""
    member_id = db.add_member(conn, FamilyMember(name="Asha"))
    report_id = db.add_report(conn, member_id, date(2026, 3, 1), None, "manual", [make_result()])
    db.delete_report(conn, report_id)
    assert count(conn, "report") == 0
    assert count(conn, "result") == 0
    assert len(db.list_members(conn)) == 1


def test_history_is_ordered_and_keeps_each_reports_range(conn) -> None:
    """History is sorted by date and each point carries the range of its own report."""
    member_id = db.add_member(conn, FamilyMember(name="Asha"))
    other_id = db.add_member(conn, FamilyMember(name="Ravi"))
    db.add_report(
        conn, member_id, date(2026, 3, 1), "Lab A", "manual",
        [make_result(value=50, high=40, tier=Tier.MILD)],
    )  # fmt: skip
    db.add_report(
        conn, member_id, date(2026, 1, 1), "Lab B", "manual",
        [make_result(value=30, high=45, tier=Tier.NORMAL), make_result("ast", 20, 0, 35, Tier.NORMAL)],
    )  # fmt: skip
    db.add_report(conn, other_id, date(2026, 2, 1), None, "manual", [make_result(value=99)])

    history = db.get_history(conn, member_id, "alt")
    assert [h["report_date"] for h in history] == [date(2026, 1, 1), date(2026, 3, 1)]
    assert [h["ref_high"] for h in history] == [45, 40]
    assert [h["tier"] for h in history] == [Tier.NORMAL, Tier.MILD]
