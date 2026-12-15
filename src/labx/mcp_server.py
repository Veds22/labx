"""Read-only MCP server (FastMCP) exposing lookup_test, classify_value and get_history."""

from __future__ import annotations

from datetime import date

from fastmcp import FastMCP

from labx import config, db
from labx.classify import classify_value as _classify
from labx.classify import is_plausible
from labx.kb.loader import load_entries
from labx.kb.loader import lookup_test as _lookup
from labx.clinician import build_summary
from labx.tools import ABNORMAL, ToolContext
from labx.tools import insights as _insights

INSTRUCTIONS = (
    "Informational lookups for family liver function test reports. Tools never diagnose, "
    "never advise on medicines, and use only the range printed on each report. "
    "Always tell the user to talk to their doctor about what results mean for them."
)


def _connect():
    """Open the family database at the configured path."""
    return db.connect(config.DB_PATH)


def lookup_test(name: str) -> dict:
    """Return the sourced KB explanation for a test name or alias (never a reference range)."""
    entry = _lookup(name, load_entries())
    if entry is None:
        return {
            "found": False,
            "message": f"No KB entry matches {name!r}.",
            "tests": list(config.TEST_IDS),
        }
    return {
        "found": True,
        "test_id": entry.get("id"),
        "canonical_name": entry.get("canonical_name"),
        "what_it_measures": (entry.get("what_it_measures") or "").strip(),
        "if_high_common_reasons": list(entry.get("if_high_common_reasons") or []),
        "if_low": (entry.get("if_low") or "").strip(),
        "sources": [s["url"] for s in entry.get("sources") or [] if isinstance(s, dict)],
        "clinically_reviewed": bool(entry.get("reviewed_by")),
    }


def classify_value(
    test_id: str, value: float, ref_low: float | None = None, ref_high: float | None = None
) -> dict:
    """Return the rule-based tier of a value against the range printed on its report."""
    if test_id not in config.TEST_IDS:
        return {"error": f"unknown test_id {test_id!r}", "valid_test_ids": list(config.TEST_IDS)}
    try:
        tier = _classify(test_id, value, ref_low, ref_high)
    except ValueError as exc:
        return {"error": str(exc)}
    return {
        "test_id": test_id,
        "value": value,
        "ref_low": ref_low,
        "ref_high": ref_high,
        "tier": tier.value,
        "out_of_range": tier.value in ABNORMAL,
        "plausible_value": is_plausible(test_id, value),
        "note": "Range comes from the report, not a generic range. Not a diagnosis.",
    }


def list_family_members() -> list[dict]:
    """List family members and how many reports each has saved."""
    conn = _connect()
    try:
        return [
            {"id": m.id, "name": m.name, "reports": len(db.list_reports(conn, m.id))}
            for m in db.list_members(conn)
        ]
    finally:
        conn.close()


def get_history(member_id: int, test_id: str) -> dict:
    """Return a family member's saved results for one test, oldest first."""
    if test_id not in config.TEST_IDS:
        return {"error": f"unknown test_id {test_id!r}", "valid_test_ids": list(config.TEST_IDS)}
    conn = _connect()
    try:
        rows = db.get_history(conn, member_id, test_id)
    finally:
        conn.close()
    points = [
        {
            "report_date": r["report_date"].isoformat()
            if isinstance(r["report_date"], date)
            else r["report_date"],
            "value": r["value"],
            "unit": r["unit"],
            "tier": r["tier"].value,
            "ref_low": r["ref_low"],
            "ref_high": r["ref_high"],
        }
        for r in rows
    ]
    return {"member_id": member_id, "test_id": test_id, "points": points, "count": len(points)}


def _member(conn, member_id: int):
    """Return the family member with this id, or None."""
    return next((m for m in db.list_members(conn) if m.id == member_id), None)


def list_reports(member_id: int) -> dict:
    """List a member's saved reports (date, lab, source, result count), newest first."""
    conn = _connect()
    try:
        if _member(conn, member_id) is None:
            return {"error": f"unknown member_id {member_id!r}"}
        rows = db.list_reports(conn, member_id)
    finally:
        conn.close()
    reports = [{**r, "report_date": r["report_date"].isoformat()} for r in rows]
    return {"member_id": member_id, "reports": reports, "count": len(reports)}


def get_insights(member_id: int) -> dict:
    """Return per-test change across ALL saved reports, each judged against its own range."""
    conn = _connect()
    try:
        if _member(conn, member_id) is None:
            return {"error": f"unknown member_id {member_id!r}"}
        fact = _insights(ToolContext(conn, member_id, load_entries()))
    finally:
        conn.close()
    return {**fact, "member_id": member_id, "note": "Data summary only. Not a diagnosis."}


def get_summary(member_id: int) -> dict:
    """Return a one-page data-only Markdown summary of all of a member's reports."""
    conn = _connect()
    try:
        member = _member(conn, member_id)
        if member is None:
            return {"error": f"unknown member_id {member_id!r}"}
        text = build_summary(conn, member, load_entries())
    finally:
        conn.close()
    return {"member_id": member_id, "markdown": text}


def build_server() -> FastMCP:
    """Create the FastMCP server with the read-only tools registered."""
    server = FastMCP("labx", instructions=INSTRUCTIONS)
    for fn in (
        lookup_test, classify_value, list_family_members, get_history,
        list_reports, get_insights, get_summary,
    ):
        server.tool(fn)
    return server


mcp = build_server()


def main() -> None:
    """Run the MCP server over stdio."""
    mcp.run()


if __name__ == "__main__":
    main()
