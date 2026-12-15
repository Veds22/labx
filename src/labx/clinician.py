"""Data-only Markdown summary of one person's saved reports for a clinician (no conclusions)."""

from __future__ import annotations

import sqlite3
from datetime import date

from labx import db
from labx.explain import TIER_TEXT
from labx.models import FamilyMember
from labx.tools import ABNORMAL, ToolContext, insights

_MOVE = {
    "toward": "toward its range",
    "away": "away from its range",
    "unchanged": "same distance from range",
    "unknown": "no range saved",
    "single": "one result only",
}
DISCLAIMER = (
    "Informational data summary generated from saved results. It is not a diagnosis and not "
    "medical advice. Each value is judged against the range printed on its own report."
)


def _g(number: float | None) -> str:
    """Format an optional number compactly."""
    return "-" if number is None else f"{number:g}"


def build_summary(conn: sqlite3.Connection, member: FamilyMember, entries: dict[str, dict]) -> str:
    """Return a Markdown summary of every saved report for a member."""
    fact = insights(ToolContext(conn, member.id, entries))
    reports = list(reversed(db.list_reports(conn, member.id)))  # oldest first
    lines = [f"# Results summary: {member.name}", "", DISCLAIMER, ""]
    lines.append(f"Generated {date.today().isoformat()}. Saved reports: {len(reports)}.")
    if not fact["rows"]:
        return "\n".join(lines + ["", "No saved results yet."]) + "\n"
    lines += [
        f"Report dates: {fact['first_date']} to {fact['last_date']}.",
        "",
        "## Per test, across all reports",
        "",
        "| Test | Reports | First | Latest | Min | Max | Out of range | Latest tier | Movement |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in fact["rows"]:
        unit = f" {r['unit']}" if r["unit"] else ""
        lines.append(
            f"| {r['test_name']} | {r['n']} | {_g(r['first_value'])}{unit} "
            f"| {_g(r['last_value'])}{unit} | {_g(r['min'])} | {_g(r['max'])} "
            f"| {r['n_out_of_range']} of {r['n']} | {TIER_TEXT[r['last_tier']]} "
            f"| {_MOVE[r['movement']]} |"
        )
    lines += [
        "",
        "## Per report",
        "",
        "| Date | Lab | Source | Results | Outside printed range |",
        "|---|---|---|---|---|",
    ]
    for report in reports:
        results = db.get_report_results(conn, report["id"])
        outside = sum(1 for x in results if x.tier and x.tier.value in ABNORMAL)
        lines.append(
            f"| {report['report_date']} | {report['lab_name'] or '-'} | {report['source']} "
            f"| {len(results)} | {outside} |"
        )
    notes = [r for r in fact["rows"] if r["n_other_units"]]
    if notes:
        lines += ["", "Earlier results in a different unit are not compared: "
                  + ", ".join(r["test_name"] for r in notes) + "."]
    return "\n".join(lines) + "\n"
