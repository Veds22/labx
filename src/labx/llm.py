"""Groq client wrapper with retry/backoff and an on-disk response cache for development."""

from __future__ import annotations


def chat(
    model: str,
    messages: list[dict],
    json_mode: bool = False,
    temperature: float = 0.0,
) -> str:
    """Send a chat completion to Groq (cached, retried) and return the text reply."""
    raise NotImplementedError
