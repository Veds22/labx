"""Tests for cleanly exhausting the LangGraph stream."""

from labx import db, graph
from labx.graph import AgentReply
from labx.models import FamilyMember


def test_stream_agent_drains_graph_after_emitting_done(monkeypatch):
    """The graph generator completes normally after its reply is yielded."""
    conn = db.connect(":memory:")
    db.init_db(conn)
    member_id = db.add_member(conn, FamilyMember(name="Asha"))
    reply = AgentReply("answer", "Checked answer.", "direct")
    exhausted = []

    class FakeGraph:
        def stream(self, _input, stream_mode):
            assert stream_mode == "values"
            yield {"reply": reply}
            exhausted.append(True)

    monkeypatch.setattr(graph, "build_graph", lambda _deps: FakeGraph())

    events = list(graph.stream_agent(conn, member_id, "question"))

    assert events == [
        ("final_chunk", "Checked answer."),
        ("done", reply),
    ]
    assert exhausted == [True]


def test_stream_agent_sends_checked_final_text_without_ai_draft(monkeypatch):
    """AI replies stream only the finalized text, never the unreviewed template draft."""
    conn = db.connect(":memory:")
    db.init_db(conn)
    member_id = db.add_member(conn, FamilyMember(name="Asha"))
    reply = AgentReply("answer", "Checked final answer.", "direct", ai_used=True)

    class FakeGraph:
        def stream(self, _input, stream_mode):
            assert stream_mode == "values"
            yield {"draft": "Template draft that should not be shown."}
            yield {"reply": reply}

    monkeypatch.setattr(graph, "build_graph", lambda _deps: FakeGraph())

    events = list(graph.stream_agent(conn, member_id, "question", use_ai=True))

    assert events == [
        ("final_chunk", "Checked final answer."),
        ("done", reply),
    ]
