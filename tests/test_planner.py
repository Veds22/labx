"""Tests for question parsing and routing decisions."""

from labx import planner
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
    assert (
        parse_question("second hughest recorded AST value", ENTRIES, [], 1).intents == ["ranked"]
    )


def test_units_question_routes_to_unit_lookup_without_report_data():
    """A general unit question needs no specific test or saved report."""
    parsed = parse_question("What are the units used?", ENTRIES, [], 1)
    assert parsed.tests == [] and parsed.intents == ["units"]

    decision = decide(
        parsed,
        member_names={1: "Asha"},
        n_reports=0,
        tests_with_data=[],
        test_names=NAMES,
    )
    assert decision.route == "execute"
    assert [step.label() for step in decision.steps] == ["units()"]


def test_liver_profile_purpose_routes_to_general_information():
    """A liver profile purpose question is distinct from a saved-results overview."""
    for question in (
        "What is liver profile done for?",
        "Why are liver function tests done?",
        "What are LFTs for?",
    ):
        parsed = parse_question(question, ENTRIES, [], 1)
        assert parsed.tests == [] and parsed.intents == ["panel_info"]

    decision = decide(
        parsed,
        member_names={1: "Asha"},
        n_reports=0,
        tests_with_data=[],
        test_names=NAMES,
    )
    assert decision.route == "execute"
    assert [step.label() for step in decision.steps] == ["panel_info()"]


def test_decide_paths():
    """Missing person asks, no reports asks, saved reports execute."""
    kw = {"tests_with_data": ["alt"], "test_names": NAMES}
    parsed = parse_question("latest ALT", ENTRIES, [], None)
    assert decide(parsed, member_names={}, n_reports=1, **kw).route == "ask"
    parsed = parse_question("latest ALT", ENTRIES, [], 1)
    assert decide(parsed, member_names={1: "Asha"}, n_reports=0, **kw).route == "ask"
    assert decide(parsed, member_names={1: "Asha"}, n_reports=2, **kw).route == "execute"


def test_plan_with_llm_validates_steps(monkeypatch):
    """Only plans with valid allowlisted tools and bounded steps are accepted."""
    monkeypatch.setattr(
        planner.llm,
        "chat",
        lambda *_args, **_kwargs: (
            '{"action":"run","steps":[{"tool":"trend","test_id":"alt"}]}'
        ),
    )
    plan = planner.plan_with_llm("How has ALT changed?")
    assert plan is not None
    assert plan.steps == [planner.Step(tool="trend", test_id="alt")]

    monkeypatch.setattr(
        planner.llm,
        "chat",
        lambda *_args, **_kwargs: (
            '{"action":"run","steps":[{"tool":"units","test_id":null}]}'
        ),
    )
    unit_plan = planner.plan_with_llm("What are the units used?")
    assert unit_plan is not None and unit_plan.steps == [planner.Step(tool="units")]

    monkeypatch.setattr(
        planner.llm,
        "chat",
        lambda *_args, **_kwargs: (
            '{"action":"run","steps":[{"tool":"panel_info","test_id":null}]}'
        ),
    )
    panel_plan = planner.plan_with_llm("What is a liver panel for?")
    assert panel_plan is not None and panel_plan.steps == [planner.Step(tool="panel_info")]

    for reply in (
        '{"action":"run","steps":[{"tool":"trend","test_id":"unknown"}]}',
        '{"action":"run","steps":[]}',
        '{"action":"ask","steps":[{"tool":"latest","test_id":"alt"}]}',
    ):
        monkeypatch.setattr(planner.llm, "chat", lambda *_args, _reply=reply, **_kwargs: _reply)
        assert planner.plan_with_llm("question") is None
