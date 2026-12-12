"""SQLite schema and CRUD for family members, reports and results."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from labx.config import DB_PATH
from labx.models import FamilyMember, Result


def connect(path: Path = DB_PATH) -> sqlite3.Connection:
    """Open a SQLite connection with foreign keys enabled and rows as dicts."""
    raise NotImplementedError


def init_db(conn: sqlite3.Connection) -> None:
    """Create the family_member, report and result tables if missing."""
    raise NotImplementedError


def add_member(conn: sqlite3.Connection, member: FamilyMember) -> int:
    """Insert a family member and return the new id."""
    raise NotImplementedError


def list_members(conn: sqlite3.Connection) -> list[FamilyMember]:
    """Return all family members."""
    raise NotImplementedError


def delete_member(conn: sqlite3.Connection, member_id: int) -> None:
    """Delete a member and cascade to their reports and results."""
    raise NotImplementedError


def add_report(
    conn: sqlite3.Connection,
    member_id: int,
    report_date: str,
    lab_name: str | None,
    source: str,
    results: list[Result],
) -> int:
    """Insert a report and its confirmed results, returning the report id."""
    raise NotImplementedError


def delete_report(conn: sqlite3.Connection, report_id: int) -> None:
    """Delete a report and its results."""
    raise NotImplementedError


def get_history(conn: sqlite3.Connection, member_id: int, test_id: str) -> list[dict]:
    """Return a member's values for one test by report date, with stored ranges."""
    raise NotImplementedError
