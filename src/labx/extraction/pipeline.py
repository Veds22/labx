"""LangGraph extraction pipeline: read PDF -> LLM structure (retry once) -> normalize."""

from __future__ import annotations

import operator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, TypedDict

from langchain_core.exceptions import OutputParserException
from langgraph.graph import END, START, StateGraph

from labx import config, llm
from labx.extraction import llm_extract, pdf
from labx.models import ExtractedReport
from labx.normalize import normalize_report

SCANNED_MESSAGE = (
    "No text found in this PDF. It may be a scan or photo, which is not supported yet. "
    "Please upload a text PDF or enter the values by hand."
)


@dataclass
class ExtractionOutcome:
    """Result of one extraction run: a report to review, or an error to show."""

    report: ExtractedReport | None = None
    error: str | None = None
    trace: list[str] = field(default_factory=list)


class ExtractState(TypedDict, total=False):
    """State passed between pipeline nodes."""

    pdf_path: str
    text: str
    parsed: ExtractedReport
    final: ExtractedReport
    error: str | None
    retryable: bool
    attempts: int
    trace: Annotated[list[str], operator.add]


def read_pdf(state: ExtractState) -> dict:
    """Read the PDF text, or set an error for unreadable and scanned files."""
    try:
        text = pdf.extract_text(Path(state["pdf_path"]))
    except Exception:  # pdfplumber raises many types for corrupt files
        return {"error": "This file could not be read as a PDF.", "trace": ["read: failed"]}
    if not text:
        return {"error": SCANNED_MESSAGE, "trace": ["read: no text layer"]}
    return {"text": text, "error": None, "trace": [f"read: {len(text)} characters"]}


def extract(state: ExtractState) -> dict:
    """Ask the LLM chain for rows; flag parse failures as retryable."""
    attempt = state.get("attempts", 0) + 1
    try:
        report = llm_extract.extract_report(state["text"])
    except OutputParserException:
        return {
            "attempts": attempt,
            "error": "The model's reply could not be parsed.",
            "retryable": True,
            "trace": [f"extract: attempt {attempt} unparseable"],
        }
    except llm.LLMError as exc:
        return {
            "attempts": attempt,
            "error": f"The AI service is unavailable: {exc}",
            "retryable": False,
            "trace": [f"extract: attempt {attempt} service error"],
        }
    return {
        "attempts": attempt,
        "parsed": report,
        "error": None,
        "retryable": False,
        "trace": [f"extract: attempt {attempt} ok, {len(report.results)} rows"],
    }


def normalize_rows(state: ExtractState) -> dict:
    """Map names and units to canonical ones and flag rows for review."""
    report = normalize_report(state["parsed"])
    flagged = sum(r.low_confidence for r in report.results)
    return {"final": report, "trace": [f"normalize: {flagged} row(s) flagged"]}


def after_read(state: ExtractState) -> str:
    """Stop on a read error, otherwise extract."""
    return "stop" if state.get("error") else "extract"


def after_extract(state: ExtractState) -> str:
    """Normalize on success, retry a parse failure once, otherwise stop."""
    if state.get("parsed") and not state.get("error"):
        return "normalize_rows"
    if state.get("retryable") and state.get("attempts", 0) < config.EXTRACT_MAX_ATTEMPTS:
        return "retry"
    return "stop"


def build_graph():
    """Compile the extraction graph."""
    graph = StateGraph(ExtractState)
    graph.add_node("read_pdf", read_pdf)
    graph.add_node("extract", extract)
    graph.add_node("normalize_rows", normalize_rows)
    graph.add_edge(START, "read_pdf")
    graph.add_conditional_edges("read_pdf", after_read, {"stop": END, "extract": "extract"})
    graph.add_conditional_edges(
        "extract",
        after_extract,
        {"normalize_rows": "normalize_rows", "retry": "extract", "stop": END},
    )
    graph.add_edge("normalize_rows", END)
    return graph.compile()


def run_extraction(pdf_path: Path | str) -> ExtractionOutcome:
    """Extract a report from a text PDF, returning rows for human review or an error."""
    state = build_graph().invoke({"pdf_path": str(pdf_path), "attempts": 0, "trace": []})
    report = state.get("final")
    return ExtractionOutcome(
        report=report,
        error=None if report else state.get("error") or "Extraction failed.",
        trace=state.get("trace", []),
    )
