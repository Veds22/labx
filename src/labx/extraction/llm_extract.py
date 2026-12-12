"""Turn report text into a validated ExtractedReport using Groq JSON output."""

from __future__ import annotations

from labx.models import ExtractedReport


def extract_report(text: str) -> ExtractedReport:
    """Ask the LLM for structured results and validate them with Pydantic."""
    raise NotImplementedError
