"""Tests for question parsing and routing decisions."""

from labx.kb.loader import load_entries
from labx.planner import decide, find_tests, parse_question

ENTRIES = load_entries()
NAMES = {t: t for t in ENTRIES}


def test_find_tests_by_alias():
    """Aliases and groups resolve to test ids."""
    assert find_tests("is my sgpt ok", ENTRIES)[0] == ["alt"]
    ids, notes = find_tests("liver enzymes", ENTRIES)
    assert {"alt", "ast", "alp", "ggt"} <= set(ids) and notes


def test_basic_intents():
    """Simple questions map to a single intent."""
    assert parse_question("What was my latest ALT?", ENTRIES, [], 1).intents == ["latest"]
    assert parse_question("Explain GGT", ENTRIES, [], 1).intents == ["explain"]
    assert parse_question("Show the trend for albumin", ENTRIES, [], 1).intents == ["trend"]


def test_decide_paths():
    """Missing person asks, no reports asks, saved reports execute."""
    kw = {"tests_with_data": ["alt"], "test_names": NAMES}
    parsed = parse_question("latest ALT", ENTRIES, [], None)
    assert decide(parsed, member_names={}, n_reports=1, **kw).route == "ask"
    parsed = parse_question("latest ALT", ENTRIES, [], 1)
    assert decide(parsed, member_names={1: "Asha"}, n_reports=0, **kw).route == "ask"
    assert decide(parsed, member_names={1: "Asha"}, n_reports=2, **kw).route == "execute"
