"""LangGraph wiring: ingest, extract, validate, confirm, classify, explain, safety, respond."""

from __future__ import annotations

from typing import TypedDict

from labx.models import ExtractedReport, Result


class LabState(TypedDict, total=False):
    """Typed state passed between graph nodes."""

    member_id: int
    source: str
    extracted: ExtractedReport
    results: list[Result]
    explanations: dict[str, str]
    questions: list[str]
    safety_violations: list[str]


def build_graph():
    """Build and compile the LangGraph workflow."""
    raise NotImplementedError
