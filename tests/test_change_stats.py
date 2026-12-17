"""Tests for the change (percent change) and stats tools and how questions route to them."""

from datetime import date

from labx import db, planner, tools
from labx.classify import classify_value
from labx.graph import ask_agent
from labx.kb.loader import load_entries
from labx.models import FamilyMember, Result

ENTRIES = load_entries()


def _db(points: dict[str, list[tuple[str, float, str]]], ref=(8, 33)):
    """Build an in-memory DB with one member; points maps test_id to (date, value, unit)."""
    conn = db.connect(":memory:")
    db.init_db(conn)
    member = db.add_member(conn, FamilyMember(name="Asha (demo)"))
    by_date: dict[str, list[Result]] = {}
    for test_id, rows in points.items():
        for when, value, unit in rows:
            tier = classify_value(test_id, value, *ref)
            by_date.setdefault(when, []).append(
                Result(test_id=test_id, value=value, unit=unit, ref_low=ref[0], ref_high=ref[1],
                       tier=tier, confirmed=True)
            )  # fmt: skip
    for when, results in by_date.items():
        db.add_report(conn, member, date.fromisoformat(when), "Lab", "manual", results)
    return conn, member


AST = {"ast": [("2026-01-10", 44, "U/L"), ("2026-04-12", 48, "U/L"), ("2026-10-20", 52, "U/L")]}


def test_pct_change_rounds_and_handles_zero():
    """Percent change is rounded to one decimal; a zero baseline is undefined."""
    assert tools.pct_change(44, 52) == 18.2
    assert tools.pct_change(48, 52) == 8.3
    assert tools.pct_change(50, 40) == -20.0
    assert tools.pct_change(0, 5) is None


def test_change_tool_previous_and_first():
    """Change reports previous-to-latest and first-to-latest with amounts."""
    conn, member = _db(AST)
    fact = tools.change(tools.ToolContext(conn, member, ENTRIES), "ast")
    assert fact["previous"]["pct"] == 8.3 and fact["previous"]["abs"] == 4
    assert fact["first"]["pct"] == 18.2 and fact["first"]["direction"] == "higher"


def test_change_single_result_and_missing():
    """One result means no change; no result means not found."""
    conn, member = _db({"ast": [("2026-01-10", 44, "U/L")]})
    ctx = tools.ToolContext(conn, member, ENTRIES)
    assert tools.change(ctx, "ast")["previous"] is None
    assert tools.change(ctx, "alt")["found"] is False


def test_change_ignores_other_units():
    """Results in a different unit are counted but never compared."""
    conn, member = _db(
        {"albumin": [("2026-01-10", 3.3, "g/dL"), ("2026-04-12", 36, "g/L")]}, ref=(3.5, 5.0)
    )
    fact = tools.change(tools.ToolContext(conn, member, ENTRIES), "albumin")
    assert fact["previous"] is None and fact["n_other_units"] == 1


def test_stats_tool():
    """Stats returns min, max, mean and the out-of-range count."""
    conn, member = _db(AST)
    fact = tools.stats(tools.ToolContext(conn, member, ENTRIES), "ast")
    assert (fact["min"], fact["max"], fact["mean"], fact["n"]) == (44, 52, 48.0, 3)
    assert fact["n_out_of_range"] == 3


def test_questions_route_to_the_new_tools():
    """Percent, difference and average wording selects change or stats, not latest."""
    def intents(question):
        return planner.parse_question(question, ENTRIES, [], 1).intents

    assert intents("Give percentage increase of AST") == ["change"]
    assert intents("how much did my ALT increase?") == ["change"]
    assert intents("what is the average ALT") == ["stats"]
    assert intents("what does my ALT mean") != ["stats"]
    assert intents("Show the trend for albumin") == ["trend"]


def test_bare_test_name_shows_note_about_default():
    """When no intent is clear, the default latest answer says so."""
    parsed = planner.parse_question("ALT", ENTRIES, [], 1)
    assert parsed.intents == ["latest"] and any("wasn't sure" in n for n in parsed.notes)


def test_end_to_end_answer_contains_code_computed_percent():
    """The full agent answers with the computed percentage and the fixed doctor line."""
    conn, member = _db(AST)
    reply = ask_agent(conn, member, "Give percentage increase of AST", entries=ENTRIES)
    assert reply.kind == "answer" and "change(ast)" in reply.steps
    assert "+18.2%" in reply.text and "+8.3%" in reply.text
    assert "talk to your doctor" in reply.text
