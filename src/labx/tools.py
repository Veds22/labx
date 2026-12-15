"""Read-only tools the agent can call: plain functions that return plain-dict facts."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from typing import Literal, get_args

from pydantic import BaseModel, model_validator

from labx import db
from labx.config import TEST_IDS

ToolName = Literal["latest", "trend", "explain", "overview", "doctor_questions"]
TOOL_NAMES: tuple[str, ...] = get_args(ToolName)
PER_TEST_TOOLS = frozenset({"latest", "trend", "explain"})  # need a test_id
DATA_TOOLS = frozenset({"latest", "trend", "overview", "doctor_questions"})  # need saved reports
ABNORMAL = ("mild", "marked", "see_doctor_promptly")


class Step(BaseModel):
    """One simple lookup: a tool, plus a test id for per-test tools."""

    tool: ToolName
    test_id: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _global_tools_have_no_test(cls, data: object) -> object:
        """Drop a stray test_id from tools that work on all tests."""
        if isinstance(data, dict) and data.get("tool") not in PER_TEST_TOOLS:
            return {**data, "test_id": None}
        return data

    @model_validator(mode="after")
    def _per_test_tools_need_a_known_test(self) -> Step:
        """Require a known test_id for per-test tools."""
        if self.tool in PER_TEST_TOOLS and self.test_id not in TEST_IDS:
            raise ValueError(f"{self.tool} needs a test_id from {TEST_IDS}")
        return self

    def label(self) -> str:
        """Return a short label such as 'trend(alt)' or 'overview()'."""
        return f"{self.tool}({self.test_id or ''})"


@dataclass
class ToolContext:
    """What the tools need: the database, the person, and the KB."""

    conn: sqlite3.Connection
    member_id: int
    entries: dict[str, dict]

    def name(self, test_id: str) -> str:
        """Return a test's canonical name, falling back to its id."""
        return (self.entries.get(test_id) or {}).get("canonical_name") or test_id


def _point(row: dict) -> dict:
    """Convert a history row into a plain, JSON-friendly point."""
    return {
        "report_date": row["report_date"].isoformat(),
        "value": row["value"],
        "unit": row["unit"],
        "tier": row["tier"].value,
        "ref_low": row["ref_low"],
        "ref_high": row["ref_high"],
        "lab_name": row["lab_name"],
    }


def _side(point: dict) -> str | None:
    """Say whether an out-of-range value is above or below the range printed on its report."""
    if point["tier"] in ("normal", "unknown_range"):
        return None
    high = point["ref_high"]
    return "above" if high is not None and point["value"] > high else "below"


def latest(ctx: ToolContext, test_id: str) -> dict:
    """Return the most recent saved result for a test, with its own range and tier."""
    base = {"kind": "latest", "test_id": test_id, "test_name": ctx.name(test_id)}
    history = db.get_history(ctx.conn, ctx.member_id, test_id)
    if not history:
        return {**base, "found": False}
    point = _point(history[-1])
    return {**base, "found": True, **point, "side": _side(point)}


def trend(ctx: ToolContext, test_id: str) -> dict:
    """Return every saved result for a test plus the change since the previous result."""
    base = {"kind": "trend", "test_id": test_id, "test_name": ctx.name(test_id)}
    history = db.get_history(ctx.conn, ctx.member_id, test_id)
    if not history:
        return {**base, "found": False}
    points = [_point(row) for row in history]
    same_unit = [p for p in points if p["unit"] == points[-1]["unit"]]
    change = None
    if len(same_unit) >= 2:
        before, after = same_unit[-2], same_unit[-1]
        if after["value"] > before["value"]:
            direction = "higher"
        elif after["value"] < before["value"]:
            direction = "lower"
        else:
            direction = "unchanged"
        change = {
            "from_value": before["value"],
            "to_value": after["value"],
            "unit": after["unit"],
            "direction": direction,
            "from_tier": before["tier"],
            "to_tier": after["tier"],
        }
    return {
        **base,
        "found": True,
        "points": points,
        "change": change,
        "n_other_units": len(points) - len(same_unit),
    }


def explain(ctx: ToolContext, test_id: str) -> dict:
    """Return the sourced KB explanation of a test (never a reference range)."""
    entry = ctx.entries.get(test_id) or {}
    what = (entry.get("what_it_measures") or "").strip()
    sources = [
        {"title": s.get("title") or s["url"], "url": s["url"]}
        for s in entry.get("sources") or []
        if isinstance(s, dict) and s.get("url")
    ]
    return {
        "kind": "explain",
        "test_id": test_id,
        "test_name": ctx.name(test_id),
        "has_entry": bool(what),
        "what_it_measures": what,
        "reasons": [str(r) for r in entry.get("if_high_common_reasons") or []],
        "if_low": (entry.get("if_low") or "").strip(),
        "sources": sources,
        "reviewed": bool(entry.get("reviewed_by")),
    }


def overview(ctx: ToolContext) -> dict:
    """Return the latest result of every in-scope test."""
    return {"kind": "overview", "rows": [latest(ctx, test_id) for test_id in TEST_IDS]}


def doctor_questions(ctx: ToolContext) -> dict:
    """Return fixed-template questions to ask a doctor, built from the latest results."""
    rows = [latest(ctx, test_id) for test_id in TEST_IDS]
    flagged = [r for r in rows if r["found"] and r["tier"] in ABNORMAL]
    questions = []
    for row in flagged:
        unit = f" {row['unit']}" if row["unit"] else ""
        questions.append(
            f"My {row['test_name']} was {row['value']:g}{unit} on {row['report_date']}, "
            f"{row['side']} the range printed on the report. What could explain this?"
        )
    if flagged:
        questions += [
            "Should any of these tests be repeated, and when?",
            "Do I need any other tests to understand these results?",
            "Could any medicines or supplements I take affect these results?",
        ]
    else:
        questions.append("Do my results need any follow-up?")
    return {"kind": "doctor_questions", "questions": questions, "n_flagged": len(flagged)}


def run_step(ctx: ToolContext, step: Step) -> dict:
    """Run one step and return its facts."""
    if step.tool == "latest":
        return latest(ctx, step.test_id)
    if step.tool == "trend":
        return trend(ctx, step.test_id)
    if step.tool == "explain":
        return explain(ctx, step.test_id)
    if step.tool == "overview":
        return overview(ctx)
    return doctor_questions(ctx)
