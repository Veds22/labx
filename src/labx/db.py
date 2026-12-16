"""SQLite schema and CRUD for family members, reports and results."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from labx.config import DB_PATH, TEST_IDS
from labx.models import FamilyMember, Result, Tier

SOURCES = ("pdf", "manual")

SCHEMA = """
CREATE TABLE IF NOT EXISTS family (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE
);
CREATE TABLE IF NOT EXISTS family_member (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    family_id INTEGER NOT NULL REFERENCES family(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    relation TEXT,
    sex TEXT,
    dob TEXT
);
CREATE TABLE IF NOT EXISTS report (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    member_id INTEGER NOT NULL REFERENCES family_member(id) ON DELETE CASCADE,
    report_date TEXT NOT NULL,
    lab_name TEXT,
    source TEXT NOT NULL CHECK (source IN ('pdf', 'manual'))
);
CREATE TABLE IF NOT EXISTS result (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_id INTEGER NOT NULL REFERENCES report(id) ON DELETE CASCADE,
    test_id TEXT NOT NULL,
    value REAL NOT NULL,
    unit TEXT,
    ref_low REAL,
    ref_high REAL,
    tier TEXT NOT NULL,
    confirmed INTEGER NOT NULL DEFAULT 0,
    UNIQUE (report_id, test_id)
);
CREATE INDEX IF NOT EXISTS idx_report_member_date ON report (member_id, report_date);
CREATE TABLE IF NOT EXISTS chat (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    member_id INTEGER NOT NULL REFERENCES family_member(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT 'New chat'
);
CREATE TABLE IF NOT EXISTS chat_message (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    chat_id INTEGER NOT NULL REFERENCES chat(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    meta_json TEXT
);
CREATE TABLE IF NOT EXISTS chat_summary (
    chat_id INTEGER PRIMARY KEY REFERENCES chat(id) ON DELETE CASCADE,
    summary TEXT NOT NULL,
    summarized_through_id INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS member_memory (
    member_id INTEGER PRIMARY KEY REFERENCES family_member(id) ON DELETE CASCADE,
    summary TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


def connect(path: Path | str = DB_PATH) -> sqlite3.Connection:
    """Open a cross-thread SQLite connection with foreign keys and named rows."""
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(conn: sqlite3.Connection) -> None:
    """Create application tables and assign legacy members to a default family."""
    conn.executescript(SCHEMA)
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(family_member)")}
    if "family_id" not in columns:
        conn.execute(
            "ALTER TABLE family_member ADD COLUMN family_id "
            "INTEGER REFERENCES family(id) ON DELETE CASCADE"
        )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_family_member_family ON family_member (family_id)"
    )
    unassigned = conn.execute(
        "SELECT COUNT(*) AS n FROM family_member WHERE family_id IS NULL"
    ).fetchone()["n"]
    if unassigned:
        family_id = _get_or_create_family(conn, "My family")
        with conn:
            conn.execute(
                "UPDATE family_member SET family_id = ? WHERE family_id IS NULL", (family_id,)
            )


def _to_member(row: sqlite3.Row) -> FamilyMember:
    """Convert a family_member row into a FamilyMember model."""
    return FamilyMember(
        id=row["id"],
        name=row["name"],
        relation=row["relation"],
        sex=row["sex"],
        dob=date.fromisoformat(row["dob"]) if row["dob"] else None,
    )


def _to_result(row: sqlite3.Row) -> Result:
    """Convert a result row into a Result model."""
    return Result(
        id=row["id"],
        report_id=row["report_id"],
        test_id=row["test_id"],
        value=row["value"],
        unit=row["unit"],
        ref_low=row["ref_low"],
        ref_high=row["ref_high"],
        tier=Tier(row["tier"]),
        confirmed=bool(row["confirmed"]),
    )


def create_family(conn: sqlite3.Connection, name: str) -> int:
    """Create a named family and return its id."""
    name = name.strip()
    if not name:
        raise ValueError("family name is required")
    try:
        with conn:
            cur = conn.execute("INSERT INTO family (name) VALUES (?)", (name,))
    except sqlite3.IntegrityError as exc:
        raise ValueError("A family with this name already exists.") from exc
    return int(cur.lastrowid)


def _get_or_create_family(conn: sqlite3.Connection, name: str) -> int:
    """Get a family by name or create it if it does not exist."""
    row = conn.execute("SELECT id FROM family WHERE name = ? COLLATE NOCASE", (name,)).fetchone()
    return int(row["id"]) if row else create_family(conn, name)


def list_families(conn: sqlite3.Connection) -> list[dict]:
    """Return family names with their member counts."""
    rows = conn.execute(
        "SELECT f.id, f.name, COUNT(m.id) AS n_members "
        "FROM family f LEFT JOIN family_member m ON m.family_id = f.id "
        "GROUP BY f.id ORDER BY f.name COLLATE NOCASE, f.id"
    ).fetchall()
    return [dict(row) for row in rows]


def delete_family(conn: sqlite3.Connection, family_id: int) -> None:
    """Delete a family and cascade to its members, reports and chats."""
    with conn:
        conn.execute("DELETE FROM family WHERE id = ?", (family_id,))


def add_member(
    conn: sqlite3.Connection, member: FamilyMember, family_id: int | None = None
) -> int:
    """Insert a family member and return the new id."""
    name = member.name.strip()
    if not name:
        raise ValueError("name is required")
    if family_id is None:
        family_id = _get_or_create_family(conn, "My family")
    if conn.execute("SELECT 1 FROM family WHERE id = ?", (family_id,)).fetchone() is None:
        raise ValueError("family not found")
    with conn:
        cur = conn.execute(
            "INSERT INTO family_member (family_id, name, relation, sex, dob) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                family_id,
                name,
                member.relation,
                member.sex,
                member.dob.isoformat() if member.dob else None,
            ),
        )
    return int(cur.lastrowid)


def list_members(conn: sqlite3.Connection) -> list[FamilyMember]:
    """Return all family members ordered by name."""
    rows = conn.execute("SELECT * FROM family_member ORDER BY name COLLATE NOCASE, id").fetchall()
    return [_to_member(row) for row in rows]


def list_family_members(conn: sqlite3.Connection, family_id: int) -> list[FamilyMember]:
    """Return only the people assigned to one family."""
    rows = conn.execute(
        "SELECT * FROM family_member WHERE family_id = ? ORDER BY name COLLATE NOCASE, id",
        (family_id,),
    ).fetchall()
    return [_to_member(row) for row in rows]


def delete_member(conn: sqlite3.Connection, member_id: int) -> None:
    """Delete a member and cascade to their reports and results."""
    with conn:
        conn.execute("DELETE FROM family_member WHERE id = ?", (member_id,))


def add_report(
    conn: sqlite3.Connection,
    member_id: int,
    report_date: date,
    lab_name: str | None,
    source: str,
    results: list[Result],
) -> int:
    """Insert a report with its confirmed, classified results and return the report id."""
    if source not in SOURCES:
        raise ValueError(f"source must be one of {SOURCES}")
    if not results:
        raise ValueError("a report needs at least one result")
    for result in results:
        if result.test_id not in TEST_IDS:
            raise ValueError(f"unknown test_id: {result.test_id!r}")
        if not result.confirmed:
            raise ValueError("results must be confirmed by the user before saving")
        if result.tier is None:
            raise ValueError("results must be classified before saving")

    with conn:
        cur = conn.execute(
            "INSERT INTO report (member_id, report_date, lab_name, source) VALUES (?, ?, ?, ?)",
            (member_id, report_date.isoformat(), lab_name, source),
        )
        report_id = int(cur.lastrowid)
        conn.executemany(
            "INSERT INTO result (report_id, test_id, value, unit, ref_low, ref_high, tier, "
            "confirmed) VALUES (?, ?, ?, ?, ?, ?, ?, 1)",
            [
                (report_id, r.test_id, r.value, r.unit, r.ref_low, r.ref_high, r.tier.value)
                for r in results
            ],
        )
    return report_id


def delete_report(conn: sqlite3.Connection, report_id: int) -> None:
    """Delete a report and its results."""
    with conn:
        conn.execute("DELETE FROM report WHERE id = ?", (report_id,))


def list_reports(conn: sqlite3.Connection, member_id: int) -> list[dict]:
    """Return a member's reports, newest first, with a result count."""
    rows = conn.execute(
        "SELECT r.id, r.report_date, r.lab_name, r.source, COUNT(res.id) AS n_results "
        "FROM report r LEFT JOIN result res ON res.report_id = r.id "
        "WHERE r.member_id = ? GROUP BY r.id ORDER BY r.report_date DESC, r.id DESC",
        (member_id,),
    ).fetchall()
    return [{**dict(row), "report_date": date.fromisoformat(row["report_date"])} for row in rows]


def get_report_results(conn: sqlite3.Connection, report_id: int) -> list[Result]:
    """Return the stored results of one report."""
    rows = conn.execute(
        "SELECT * FROM result WHERE report_id = ? ORDER BY id", (report_id,)
    ).fetchall()
    return [_to_result(row) for row in rows]


def get_history(conn: sqlite3.Connection, member_id: int, test_id: str) -> list[dict]:
    """Return a member's values for one test by report date, with each report's own range."""
    rows = conn.execute(
        "SELECT r.id AS report_id, r.report_date, r.lab_name, res.value, res.unit, "
        "res.ref_low, res.ref_high, res.tier "
        "FROM result res JOIN report r ON r.id = res.report_id "
        "WHERE r.member_id = ? AND res.test_id = ? ORDER BY r.report_date, r.id",
        (member_id, test_id),
    ).fetchall()
    return [
        {
            **dict(row),
            "report_date": date.fromisoformat(row["report_date"]),
            "tier": Tier(row["tier"]),
        }
        for row in rows
    ]


def get_memory(conn: sqlite3.Connection, member_id: int) -> str | None:
    """Return a member's saved question-topic notes, or None."""
    row = conn.execute(
        "SELECT summary FROM member_memory WHERE member_id = ?", (member_id,)
    ).fetchone()
    return row["summary"] if row else None


def set_memory(conn: sqlite3.Connection, member_id: int, summary: str) -> None:
    """Create or replace a member's saved notes."""
    with conn:
        conn.execute(
            "INSERT INTO member_memory (member_id, summary) VALUES (?, ?) "
            "ON CONFLICT(member_id) DO UPDATE SET summary = excluded.summary, "
            "updated_at = datetime('now')",
            (member_id, summary),
        )


def clear_memory(conn: sqlite3.Connection, member_id: int) -> None:
    """Delete a member's saved notes."""
    with conn:
        conn.execute("DELETE FROM member_memory WHERE member_id = ?", (member_id,))


def create_chat(conn: sqlite3.Connection, member_id: int, title: str = "New chat") -> int:
    """Create a chat for a family member and return its id."""
    with conn:
        cur = conn.execute(
            "INSERT INTO chat (member_id, title) VALUES (?, ?)", (member_id, title)
        )
    return int(cur.lastrowid)


def list_chats(conn: sqlite3.Connection, member_id: int) -> list[dict]:
    """Return a member's chats newest first, including each chat's message count."""
    rows = conn.execute(
        "SELECT c.id, c.title, COUNT(m.id) AS n_messages "
        "FROM chat c LEFT JOIN chat_message m ON m.chat_id = c.id "
        "WHERE c.member_id = ? GROUP BY c.id ORDER BY c.id DESC",
        (member_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def rename_chat(conn: sqlite3.Connection, chat_id: int, title: str) -> None:
    """Set a chat's title."""
    with conn:
        conn.execute("UPDATE chat SET title = ? WHERE id = ?", (title, chat_id))


def delete_chat(conn: sqlite3.Connection, chat_id: int) -> None:
    """Delete a chat and its messages."""
    with conn:
        conn.execute("DELETE FROM chat WHERE id = ?", (chat_id,))


def add_message(
    conn: sqlite3.Connection, chat_id: int, role: str, content: str, meta_json: str | None = None
) -> int:
    """Add a message to a chat and return its id."""
    with conn:
        cur = conn.execute(
            "INSERT INTO chat_message (chat_id, role, content, meta_json) VALUES (?, ?, ?, ?)",
            (chat_id, role, content, meta_json),
        )
    return int(cur.lastrowid)


def list_messages(conn: sqlite3.Connection, chat_id: int) -> list[dict]:
    """Return a chat's messages in insertion order."""
    rows = conn.execute(
        "SELECT id, chat_id, role, content, meta_json FROM chat_message "
        "WHERE chat_id = ? ORDER BY id",
        (chat_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def get_chat_summary(conn: sqlite3.Connection, chat_id: int) -> dict | None:
    """Return a chat's rolling summary and the last message included in it."""
    row = conn.execute(
        "SELECT summary, summarized_through_id FROM chat_summary WHERE chat_id = ?", (chat_id,)
    ).fetchone()
    return dict(row) if row else None


def set_chat_summary(
    conn: sqlite3.Connection, chat_id: int, summary: str, summarized_through_id: int
) -> None:
    """Create or replace a chat's rolling summary and its message cursor."""
    with conn:
        conn.execute(
            "INSERT INTO chat_summary (chat_id, summary, summarized_through_id) "
            "VALUES (?, ?, ?) ON CONFLICT(chat_id) DO UPDATE SET "
            "summary = excluded.summary, summarized_through_id = excluded.summarized_through_id",
            (chat_id, summary, summarized_through_id),
        )
