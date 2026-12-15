"""Glue between agent replies and stored chat messages (no Streamlit, so it is testable)."""

from __future__ import annotations

import json

from labx.graph import AgentReply

_META_FIELDS = (
    "kind",
    "mode",
    "steps",
    "options",
    "intents",
    "tests",
    "member_id",
    "ai_used",
    "trace",
)


def reply_to_meta(reply: AgentReply) -> str:
    """Serialize the non-text parts of a reply so a stored message can be shown again."""
    return json.dumps({f: getattr(reply, f) for f in _META_FIELDS})


def reply_from_meta(content: str, meta_json: str | None) -> AgentReply | None:
    """Rebuild an AgentReply from a stored assistant message, or None if meta is missing."""
    if not meta_json:
        return None
    try:
        meta = json.loads(meta_json)
        return AgentReply(text=content, **{f: meta[f] for f in _META_FIELDS if f in meta})
    except (ValueError, TypeError):
        return None


def prior_context(messages: list[dict]) -> dict[str, list[str]]:
    """Return the intents and tests of the last answered turn, for follow-up questions."""
    for message in reversed(messages):
        if message["role"] != "assistant":
            continue
        reply = reply_from_meta(message["content"], message.get("meta_json"))
        if reply and reply.kind != "refuse":
            return {"intents": list(reply.intents), "tests": list(reply.tests)}
    return {"intents": [], "tests": []}


def history_text(messages: list[dict], turns: int = 6, width: int = 300) -> str:
    """Return the last few messages as plain text, as short-term context for the model."""
    lines = [f"{m['role']}: {m['content'][:width]}" for m in messages[-turns:]]
    return "\n".join(lines)


def build_context(notes: str | None, messages: list[dict]) -> str:
    """Combine saved topic notes with the last few turns into one context string."""
    head = f"Saved notes about what this person asks about: {notes}\n" if notes else ""
    return head + history_text(messages)


def history_text(messages: list[dict], turns: int = 6, width: int = 300) -> str:
    """Return the last few messages as plain text, as short-term context for the model."""
    lines = [f"{m['role']}: {m['content'][:width]}" for m in messages[-turns:]]
    return "\n".join(lines)


def build_context(notes: str | None, messages: list[dict]) -> str:
    """Combine saved topic notes with the last few turns into one context string."""
    head = f"Saved notes about what this person asks about: {notes}\n" if notes else ""
    return head + history_text(messages)
