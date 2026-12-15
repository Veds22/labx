"""Tests for storing agent replies and restoring follow-up context."""

from labx.chat_store import (
    build_context,
    history_text,
    prior_context,
    reply_from_meta,
    reply_to_meta,
)
from labx.graph import AgentReply


def _reply(kind="answer", intents=("trend",), tests=("alt",)):
    """Build a small AgentReply for tests."""
    return AgentReply(kind, "text", "direct", intents=list(intents), tests=list(tests), trace=["t"])


def test_meta_roundtrip():
    """A reply survives serialization with its text supplied from the message."""
    back = reply_from_meta("hello", reply_to_meta(_reply()))
    assert back.text == "hello" and back.intents == ["trend"] and back.tests == ["alt"]


def test_prior_context_skips_refusals_and_bad_meta():
    """Follow-up context comes from the last non-refused answer; bad meta is ignored."""
    msgs = [
        {"role": "assistant", "content": "a", "meta_json": reply_to_meta(_reply())},
        {"role": "user", "content": "q", "meta_json": None},
        {
            "role": "assistant",
            "content": "no",
            "meta_json": reply_to_meta(_reply("refuse", (), ())),
        },
        {"role": "assistant", "content": "x", "meta_json": "not json"},
    ]
    assert prior_context(msgs) == {"intents": ["trend"], "tests": ["alt"]}
    assert prior_context([]) == {"intents": [], "tests": []}


def test_history_and_context_text():
    """History keeps the last turns; the summary comes first in the combined context."""
    msgs = [{"role": "user", "content": "hi"}, {"role": "assistant", "content": "yo"}]
    assert history_text(msgs, turns=1) == "assistant: yo"
    assert build_context("Asks about ALT.", msgs).startswith("Earlier conversation summary:")
    assert build_context(None, []) == ""
