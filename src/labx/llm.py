"""LangChain Groq wrapper with retry/backoff and an optional on-disk cache for development."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path

from langchain_core.messages import convert_to_messages

from labx import config


class LLMError(Exception):
    """Raised when the model cannot be reached or returns nothing usable."""


def _model(model: str, temperature: float, json_mode: bool):
    """Build a LangChain ChatGroq runnable, or raise LLMError if no key is set."""
    key = config.groq_api_key()
    if not key:
        raise LLMError("GROQ_API_KEY is not set")
    from langchain_groq import ChatGroq  # imported lazily so the app starts without a key

    chat_model = ChatGroq(model=model, temperature=temperature, api_key=key, max_retries=0)
    return chat_model.bind(response_format={"type": "json_object"}) if json_mode else chat_model


def _cache_path(model: str, messages: list[dict], json_mode: bool, temperature: float) -> Path:
    """Return the cache file for one exact request."""
    payload = json.dumps([model, messages, json_mode, temperature], sort_keys=True)
    return config.LLM_CACHE_DIR / f"{hashlib.sha256(payload.encode()).hexdigest()}.txt"


def _is_retryable(exc: Exception) -> bool:
    """Return True for rate limits, timeouts, connection problems and server errors."""
    import groq

    return isinstance(exc, (groq.RateLimitError, groq.APIConnectionError, groq.InternalServerError))


def _text(reply: object) -> str:
    """Return the text of a LangChain message reply."""
    content = getattr(reply, "content", reply)
    return content.strip() if isinstance(content, str) else ""


def chat(
    model: str,
    messages: list[dict],
    json_mode: bool = False,
    temperature: float = 0.0,
) -> str:
    """Send a chat completion through LangChain ChatGroq (retried) and return the text reply."""
    import groq

    cache = _cache_path(model, messages, json_mode, temperature)
    if config.LLM_CACHE_ENABLED and cache.is_file():
        return cache.read_text(encoding="utf-8")

    runnable = _model(model, temperature, json_mode)
    lc_messages = convert_to_messages(messages)
    last: Exception | None = None
    for attempt in range(config.LLM_MAX_RETRIES):
        try:
            text = _text(runnable.invoke(lc_messages))
            if not text:
                raise LLMError("the model returned an empty reply")
            if config.LLM_CACHE_ENABLED:
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(text, encoding="utf-8")
            return text
        except LLMError:
            raise
        except groq.GroqError as exc:
            last = exc
            if not _is_retryable(exc):
                break
            if attempt + 1 < config.LLM_MAX_RETRIES:
                time.sleep(config.LLM_BACKOFF_SECONDS * 2**attempt)
    raise LLMError(f"Groq request failed: {type(last).__name__}: {last}")
