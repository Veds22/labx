"""Tests for general liver profile information in chat."""

from labx import db, explain, guard, planner
from labx.graph import ask_agent
from labx.models import FamilyMember


def test_liver_profile_purpose_answers_without_saved_reports():
    """The general panel explanation is available without reading report data."""
    conn = db.connect(":memory:")
    db.init_db(conn)
    member_id = db.add_member(conn, FamilyMember(name="Asha"))

    reply = ask_agent(conn, member_id, "What is liver profile done for?")

    assert reply.kind == "answer"
    assert reply.steps == ["panel_info()"]
    assert "assess how the liver is working" in reply.text
    assert "cannot diagnose a specific disease" in reply.text
    assert "MedlinePlus Medical Test" in reply.text
    assert "https://medlineplus.gov/lab-tests/liver-function-tests/" in reply.text


def test_ai_plan_can_select_panel_info_without_report_data(monkeypatch):
    """The AI planner can use the general panel tool after the scope check."""
    conn = db.connect(":memory:")
    db.init_db(conn)
    member_id = db.add_member(conn, FamilyMember(name="Asha"))
    plan = planner.Plan(action="run", steps=[planner.Step(tool="panel_info")])
    monkeypatch.setattr(guard, "classify_scope", lambda _question: "in_scope")
    monkeypatch.setattr(planner, "plan_with_llm", lambda _question: plan)
    monkeypatch.setattr(
        explain, "phrase_with_llm", lambda _question, draft, _history="": draft
    )
    monkeypatch.setattr(guard, "judge_safe", lambda _text: True)

    reply = ask_agent(conn, member_id, "What is liver profile done for?", use_ai=True)

    assert reply.kind == "answer"
    assert reply.mode == "ai_planned"
    assert reply.steps == ["panel_info()"]
    assert reply.ai_used
