"""Tests for the AI scope classifier, the safety judge and their place in the agent graph."""

from datetime import date

import pytest

from labx import db, explain, guard, llm, planner
from labx.classify import classify_value
from labx.graph import ask_agent, stream_agent
from labx.models import FamilyMember, Result

SAFE_TEXT = "ALT is mild at 78 U/L on 2026-01-10, outside the range printed on that report."


def _chat(reply):
    """Return a fake llm.chat that returns a fixed reply or raises it if it is an error."""

    def fake(*args, **kwargs):
        """Fake model call."""
        if isinstance(reply, Exception):
            raise reply
        return reply

    return fake


@pytest.fixture
def agent_db():
    """In-memory DB with one member and one ALT report."""
    conn = db.connect(":memory:")
    db.init_db(conn)
    mid = db.add_member(conn, FamilyMember(name="Asha"))
    row = Result(
        test_id="alt",
        value=78,
        unit="U/L",
        ref_low=0,
        ref_high=40,
        tier=classify_value("alt", 78, 0, 40),
        confirmed=True,
    )
    db.add_report(conn, mid, date(2026, 1, 10), "Lab", "manual", [row])
    return conn, mid


def test_classify_scope_parses_and_fails_safe(monkeypatch):
    """Known labels pass through; junk and model errors become 'unknown'."""
    monkeypatch.setattr(llm, "chat", _chat('{"label": "diagnosis"}'))
    assert guard.classify_scope("q") == "diagnosis"
    monkeypatch.setattr(llm, "chat", _chat('{"label": "banana"}'))
    assert guard.classify_scope("q") == "unknown"
    monkeypatch.setattr(llm, "chat", _chat(llm.LLMError("down")))
    assert guard.classify_scope("q") == "unknown"


def test_judge_fails_closed(monkeypatch):
    """Only an explicit safe=true approves; errors and junk reject."""
    monkeypatch.setattr(llm, "chat", _chat('{"safe": true}'))
    assert guard.judge_safe("x") is True
    for reply in ('{"safe": false}', "nonsense", llm.LLMError("down")):
        monkeypatch.setattr(llm, "chat", _chat(reply))
        assert guard.judge_safe("x") is False


def test_blocked_scope_redirects_without_reading_data(monkeypatch, agent_db):
    """A blocked scope label returns the fixed redirect and runs no steps."""
    conn, mid = agent_db
    monkeypatch.setattr(guard, "classify_scope", lambda q: "diagnosis")
    reply = ask_agent(conn, mid, "What is my ALT?", use_ai=True)
    assert reply.kind == "refuse" and not reply.steps and "can't diagnose" in reply.text


def test_ai_wording_needs_judge_approval(monkeypatch, agent_db):
    """AI wording is used only when the judge approves; otherwise the template is shown."""
    conn, mid = agent_db
    monkeypatch.setattr(guard, "classify_scope", lambda q: "in_scope")
    monkeypatch.setattr(
        planner,
        "plan_with_llm",
        lambda _q: planner.Plan(action="run", steps=[planner.Step(tool="latest", test_id="alt")]),
    )
    monkeypatch.setattr(explain, "phrase_with_llm", lambda q, d, h="": SAFE_TEXT)
    monkeypatch.setattr(guard, "judge_safe", lambda t: True)
    assert ask_agent(conn, mid, "What was my latest ALT?", use_ai=True).ai_used is True
    monkeypatch.setattr(guard, "judge_safe", lambda t: False)
    assert ask_agent(conn, mid, "What was my latest ALT?", use_ai=True).ai_used is False


def test_ai_plan_selects_and_runs_a_tool(monkeypatch, agent_db):
    """A valid AI plan takes precedence over rule routing and executes through ToolNode."""
    conn, mid = agent_db
    monkeypatch.setattr(guard, "classify_scope", lambda _q: "in_scope")
    monkeypatch.setattr(
        planner,
        "plan_with_llm",
        lambda _q: planner.Plan(action="run", steps=[planner.Step(tool="trend", test_id="alt")]),
    )
    monkeypatch.setattr(explain, "phrase_with_llm", lambda _q, _d, _h="": SAFE_TEXT)
    monkeypatch.setattr(guard, "judge_safe", lambda _text: True)

    reply = ask_agent(conn, mid, "What was my latest ALT?", use_ai=True)

    assert reply.mode == "ai_planned"
    assert reply.steps == ["trend(alt)"]
    assert "tool node ran: trend(alt)" in reply.trace


def test_stream_agent_yields_safe_template_before_ai_phrase(monkeypatch, agent_db):
    """Checked template chunks reach the caller before the optional wording model runs."""
    conn, mid = agent_db
    phrase_called = False

    def phrase(_question, _draft, _history=""):
        nonlocal phrase_called
        phrase_called = True
        return SAFE_TEXT

    monkeypatch.setattr(guard, "classify_scope", lambda _q: "in_scope")
    monkeypatch.setattr(
        planner,
        "plan_with_llm",
        lambda _q: planner.Plan(action="run", steps=[planner.Step(tool="latest", test_id="alt")]),
    )
    monkeypatch.setattr(explain, "phrase_with_llm", phrase)
    monkeypatch.setattr(guard, "judge_safe", lambda _text: True)

    events = stream_agent(conn, mid, "What was my latest ALT?", use_ai=True)
    first_type, first_chunk = next(events)

    assert first_type == "chunk" and isinstance(first_chunk, str)
    assert not phrase_called
    rest = list(events)
    assert phrase_called
    assert rest[-1][0] == "done"


def test_scope_classifier_down_still_answers(monkeypatch, agent_db):
    """If the classifier is unavailable the rule-based path still answers safely."""
    conn, mid = agent_db

    def boom(q, d, h=""):
        """Simulate a model outage."""
        raise llm.LLMError("x")

    monkeypatch.setattr(guard, "classify_scope", lambda q: "unknown")
    monkeypatch.setattr(planner, "plan_with_llm", lambda _q: None)
    monkeypatch.setattr(explain, "phrase_with_llm", boom)
    reply = ask_agent(conn, mid, "What was my latest ALT?", use_ai=True)
    assert reply.kind == "answer" and reply.mode == "direct" and not reply.ai_used
    assert "AI planner: no usable plan; using rules" in reply.trace
