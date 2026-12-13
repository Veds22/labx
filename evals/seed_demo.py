"""Seed a dev database from the synthetic labels (no LLM needed) to try charts and the UI."""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import date
from pathlib import Path

from labx import config, db
from labx.classify import classify_value
from labx.models import FamilyMember, Result

RELATIONS = {"Asha (demo)": "Self", "Ravi (demo)": "Parent"}


def seed(conn: sqlite3.Connection, labels_dir: Path = config.LABELS_DIR) -> int:
    """Insert demo members and their reports (rule-classified); return reports added."""
    existing = {member.name for member in db.list_members(conn)}
    member_ids: dict[str, int] = {}
    added = 0
    for path in sorted(labels_dir.glob("*.json")):
        label = json.loads(path.read_text(encoding="utf-8"))
        name = label["member"]
        if name in existing:
            continue
        if name not in member_ids:
            member_ids[name] = db.add_member(
                conn, FamilyMember(name=name, relation=RELATIONS.get(name))
            )
        results = [
            Result(
                test_id=r["test_id"], value=r["value"], unit=r["unit"], ref_low=r["ref_low"],
                ref_high=r["ref_high"], confirmed=True,
                tier=classify_value(r["test_id"], r["value"], r["ref_low"], r["ref_high"]),
            )
            for r in label["results"]
        ]  # fmt: skip
        db.add_report(
            conn, member_ids[name], date.fromisoformat(label["report_date"]),
            label["lab_name"], "pdf", results,
        )  # fmt: skip
        added += 1
    return added


def main() -> None:
    """CLI entry point: seed the database given by --db (default: the app database)."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default=str(config.DB_PATH), help="SQLite file to seed")
    args = parser.parse_args()
    conn = db.connect(args.db)
    db.init_db(conn)
    print(f"seeded {seed(conn)} reports into {args.db}")
    conn.close()


if __name__ == "__main__":
    main()
