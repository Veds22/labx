"""Tests for per-person notes: storage, cascade wipe, and the save-time safety filter."""

import pytest

from labx import db, guard, llm, memory
from labx.chat_store import build_context
from labx.models import FamilyMember


@pytest.fixture
def setup(monkeypatch):
    """In-memory DB with one member and an approving judge."""
    conn = db.connect(":memory:")
    db.init_db(conn)
    mid = db.add_member(conn, FamilyMember(name="Asha"))
    monkeypatch.setattr(guard, "judge_safe", lambda t: True)
    return conn, mid


def _say(monkeypatch, text):
    """Make the model return fixed text."""
    monkeypatch.setattr(llm, "chat", lambda *a, **k: text)


def test_safe_notes_are_saved(monkeypatch, setup):
    """Topic-only notes pass the filter and replace the old notes."""
    conn, mid = setup
    _say(monkeypatch, "Asks about ALT trends. Prefers short answers.")
    assert memory.update_summary(conn, mid, "How is my ALT changing?", "ALT: ...")
    assert db.get_memory(conn, mid) == "Asks about ALT trends. Prefers short answers."


@pytest.mark.parametrize(
    "bad",
    [
        "ALT was 78 on the last report.",
        "You probably have hepatitis.",
        "The user is fine, nothing to worry about.",
        "Should stop taking the medicine.",
    ],
)
def test_unsafe_notes_are_rejected_and_old_kept(monkeypatch, setup, bad):
    """Numbers, diagnoses, reassurance and medicine advice never reach storage."""
    conn, mid = setup
    db.set_memory(conn, mid, "Old note.")
    _say(monkeypatch, bad)
    assert memory.update_summary(conn, mid, "q", "a") is False
    assert db.get_memory(conn, mid) == "Old note."


def test_judge_veto_and_model_error(monkeypatch, setup):
    """A judge veto or a model failure keeps the old notes."""
    conn, mid = setup
    _say(monkeypatch, "Asks about albumin.")
    monkeypatch.setattr(guard, "judge_safe", lambda t: False)
    assert memory.update_summary(conn, mid, "q", "a") is False

    def boom(*a, **k):
        """Simulate a model outage."""
        raise llm.LLMError("x")

    monkeypatch.setattr(llm, "chat", boom)
    assert memory.update_summary(conn, mid, "q", "a") is False
    assert db.get_memory(conn, mid) is None


def test_clear_and_cascade(setup):
    """Notes can be cleared, and deleting the member wipes them."""
    conn, mid = setup
    db.set_memory(conn, mid, "Asks about GGT.")
    db.clear_memory(conn, mid)
    assert db.get_memory(conn, mid) is None
    db.set_memory(conn, mid, "Asks about GGT.")
    db.delete_member(conn, mid)
    assert db.get_memory(conn, mid) is None


def test_build_context_includes_notes():
    """Notes come first, then recent turns."""
    ctx = build_context("Asks about ALT.", [{"role": "user", "content": "hi"}])
    assert ctx.startswith("Saved notes") and "user: hi" in ctx
    assert build_context(None, []) == ""
