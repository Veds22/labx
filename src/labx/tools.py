"""Read-only tools the agent can call: plain functions that return plain-dict facts."""

from __future__ import annotations

import sqlite3
import statistics
from dataclasses import dataclass
from typing import Literal, get_args

from pydantic import BaseModel, model_validator

from labx import db
from labx.config import TEST_IDS

ToolName = Literal[
    "latest",
    "trend",
    "ranked",
    "explain",
    "overview",
    "doctor_questions",
    "insights",
    "units",
    "panel_info",
    "change",
    "stats",
]
TOOL_NAMES: tuple[str, ...] = get_args(ToolName)
PER_TEST_TOOLS = frozenset(
    {"latest", "trend", "ranked", "explain", "change", "stats"}
)  # need a test_id
DATA_TOOLS = frozenset(
    {"latest", "trend", "ranked", "overview", "doctor_questions", "insights", "change", "stats"}
)  # need saved reports
ABNORMAL = ("mild", "marked", "see_doctor_promptly")


class Step(BaseModel):
    """One simple lookup: a tool, plus a test id for per-test tools."""

    tool: ToolName
    test_id: str | None = None

    @model_validator(mode="before")
    @classmethod
    def _global_tools_have_no_test(cls, data: object) -> object:
        """Drop a stray test_id from tools that work on all tests."""
        if (
            isinstance(data, dict)
            and data.get("tool") not in PER_TEST_TOOLS
            and data.get("tool") != "units"
        ):
            return {**data, "test_id": None}
        return data

    @model_validator(mode="after")
    def _per_test_tools_need_a_known_test(self) -> Step:
        """Require a known test_id for per-test tools."""
        if self.tool in PER_TEST_TOOLS and self.test_id not in TEST_IDS:
            raise ValueError(f"{self.tool} needs a test_id from {TEST_IDS}")
        if self.tool == "units" and self.test_id is not None and self.test_id not in TEST_IDS:
            raise ValueError(f"units test_id must be one of {TEST_IDS}")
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
    return {**base, "found": True, **point, "side": _side(point), "n_reports": len(history)}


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


def ranked(ctx: ToolContext, test_id: str) -> dict:
    """Rank a test's saved values from highest to lowest, grouped by exact unit."""
    history = db.get_history(ctx.conn, ctx.member_id, test_id)
    grouped: dict[str | None, list[dict]] = {}
    for row in history:
        point = _point(row)
        grouped.setdefault(point["unit"], []).append(point)
    groups = [
        {
            "unit": unit,
            "points": sorted(points, key=lambda point: point["value"], reverse=True),
        }
        for unit, points in sorted(grouped.items(), key=lambda item: item[0] or "")
    ]
    return {
        "kind": "ranked",
        "test_id": test_id,
        "test_name": ctx.name(test_id),
        "found": bool(history),
        "groups": groups,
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


def _deviation(point: dict) -> float | None:
    """Return how far a value sits outside its own report's range, as a fraction of the limit."""
    low, high, value = point["ref_low"], point["ref_high"], point["value"]
    if high and value > high:
        return (value - high) / high
    if low and value < low:
        return (low - value) / low
    return 0.0 if (low is not None or high is not None) else None


def _movement(first: dict, last: dict, n: int) -> str:
    """Say whether a test moved toward or away from the range printed on its own reports."""
    d0, d1 = _deviation(first), _deviation(last)
    if n < 2:
        return "single"
    if d0 is None or d1 is None:
        return "unknown"
    return "toward" if d1 < d0 else ("away" if d1 > d0 else "unchanged")


def insights(ctx: ToolContext) -> dict:
    """Return per-test change across ALL saved reports, each judged against its own range."""
    rows: list[dict] = []
    for test_id in TEST_IDS:
        history = db.get_history(ctx.conn, ctx.member_id, test_id)
        if not history:
            continue
        points = [_point(row) for row in history]
        same = [p for p in points if p["unit"] == points[-1]["unit"]]
        first, last = same[0], same[-1]
        values = [p["value"] for p in same]
        rows.append({
            "test_id": test_id, "test_name": ctx.name(test_id), "n": len(same),
            "unit": last["unit"], "first_date": first["report_date"],
            "last_date": last["report_date"], "first_value": first["value"],
            "last_value": last["value"], "min": min(values), "max": max(values),
            "movement": _movement(first, last, len(same)),
            "first_tier": first["tier"], "last_tier": last["tier"],
            "n_out_of_range": sum(p["tier"] in ABNORMAL for p in same),
            "n_other_units": len(points) - len(same),
        })  # fmt: skip
    return {
        "kind": "insights", "rows": rows,
        "n_reports": max((r["n"] for r in rows), default=0),
        "first_date": min((r["first_date"] for r in rows), default=None),
        "last_date": max((r["last_date"] for r in rows), default=None),
    }  # fmt: skip


def units(ctx: ToolContext, test_id: str | None = None) -> dict:
    """Return the recognized report unit labels, optionally for one test."""
    test_ids = [test_id] if test_id else TEST_IDS
    return {
        "kind": "units",
        "rows": [
            {
                "test_id": current_id,
                "test_name": ctx.name(current_id),
                "unit_variants": [
                    str(unit)
                    for unit in (ctx.entries.get(current_id) or {}).get("unit_variants", [])
                ],
            }
            for current_id in test_ids
        ],
    }


def panel_info() -> dict:
    """Return sourced general information about why a liver profile is done."""
    return {
        "kind": "panel_info",
        "summary": (
            "A liver profile, also called liver function tests or a liver panel, is a group of "
            "blood tests that measures substances made or processed by the liver. It can help "
            "assess how the liver is working and look for signs of liver injury or disease, or "
            "monitor a known liver condition. The tests reflect different aspects of the liver; "
            "the panel alone usually cannot diagnose a specific disease, and abnormal results "
            "may need follow-up testing."
        ),
        "sources": [
            {
                "title": "Liver Function Tests: MedlinePlus Medical Test",
                "url": "https://medlineplus.gov/lab-tests/liver-function-tests/",
            }
        ],
    }


def pct_change(old: float, new: float) -> float | None:
    """Return the percent change from old to new (1 decimal), or None when old is zero."""
    return None if old == 0 else round((new - old) / old * 100, 1)


def _pair(before: dict, after: dict) -> dict:
    """Describe the change between two same-unit points, computed in code never by the model."""
    diff = round(after["value"] - before["value"], 6)
    return {
        "from_date": before["report_date"], "from_value": before["value"],
        "to_date": after["report_date"], "to_value": after["value"],
        "unit": after["unit"], "abs": diff, "pct": pct_change(before["value"], after["value"]),
        "direction": "higher" if diff > 0 else ("lower" if diff < 0 else "unchanged"),
        "from_tier": before["tier"], "to_tier": after["tier"],
    }  # fmt: skip


def change(ctx: ToolContext, test_id: str) -> dict:
    """Return amount and percent change previous-to-latest and first-to-latest (same unit only)."""
    base = {"kind": "change", "test_id": test_id, "test_name": ctx.name(test_id)}
    history = db.get_history(ctx.conn, ctx.member_id, test_id)
    if not history:
        return {**base, "found": False}
    points = [_point(row) for row in history]
    same = [p for p in points if p["unit"] == points[-1]["unit"]]
    return {
        **base,
        "found": True,
        "n": len(same),
        "n_other_units": len(points) - len(same),
        "previous": _pair(same[-2], same[-1]) if len(same) >= 2 else None,
        "first": _pair(same[0], same[-1]) if len(same) >= 3 else None,
    }


def stats(ctx: ToolContext, test_id: str) -> dict:
    """Return min, max, mean and out-of-range count across saved results in the latest unit."""
    base = {"kind": "stats", "test_id": test_id, "test_name": ctx.name(test_id)}
    history = db.get_history(ctx.conn, ctx.member_id, test_id)
    if not history:
        return {**base, "found": False}
    points = [_point(row) for row in history]
    same = [p for p in points if p["unit"] == points[-1]["unit"]]
    values = [p["value"] for p in same]
    return {
        **base,
        "found": True,
        "n": len(same),
        "unit": same[-1]["unit"],
        "min": min(values),
        "max": max(values),
        "mean": round(statistics.fmean(values), 2),
        "n_out_of_range": sum(p["tier"] in ABNORMAL for p in same),
        "last_tier": same[-1]["tier"],
        "n_other_units": len(points) - len(same),
    }


def run_step(ctx: ToolContext, step: Step) -> dict:
    """Run one step and return its facts."""
    if step.tool == "latest":
        return latest(ctx, step.test_id)
    if step.tool == "trend":
        return trend(ctx, step.test_id)
    if step.tool == "ranked":
        return ranked(ctx, step.test_id)
    if step.tool == "explain":
        return explain(ctx, step.test_id)
    if step.tool == "change":
        return change(ctx, step.test_id)
    if step.tool == "stats":
        return stats(ctx, step.test_id)
    if step.tool == "overview":
        return overview(ctx)
    if step.tool == "insights":
        return insights(ctx)
    if step.tool == "units":
        return units(ctx, step.test_id)
    if step.tool == "panel_info":
        return panel_info()
    return doctor_questions(ctx)
