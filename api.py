"""FastAPI layer that exposes the labx core (family, reports, history, chat agent) to the web UI."""

from __future__ import annotations

import json
import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from labx import config, db
from labx.classify import classify_value, is_plausible
from labx.extraction.pipeline import run_extraction
from labx.graph import ask_agent
from labx.kb.loader import load_entries
from labx.models import FamilyMember, Result

app = FastAPI(title="labx API", description="Informational only. Not a diagnosis.")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@lru_cache
def kb() -> dict[str, dict]:
    """Load the KB once per server run."""
    return load_entries()


@contextmanager
def session() -> Iterator[sqlite3.Connection]:
    """Open a per-request SQLite connection (same thread) and always close it."""
    conn = db.connect()
    try:
        db.init_db(conn)
        yield conn
    finally:
        conn.close()


def _require_member(conn: sqlite3.Connection, member_id: int) -> None:
    """Raise 404 if the family member does not exist."""
    if not any(m.id == member_id for m in db.list_members(conn)):
        raise HTTPException(404, "Person not found")


def _test_name(test_id: str) -> str:
    """Return a test's canonical name, falling back to its id."""
    return kb().get(test_id, {}).get("canonical_name", test_id)


# --- Request bodies -----------------------------------------------------------
class MemberIn(BaseModel):
    """Body for adding a family member."""

    name: str
    relation: str | None = None
    sex: str | None = None
    dob: date | None = None


class ResultIn(BaseModel):
    """One entered value with the range printed on the report."""

    test_id: str
    value: float = Field(ge=0)
    unit: str | None = None
    ref_low: float | None = None
    ref_high: float | None = None


class ReportIn(BaseModel):
    """Body for saving a manually entered report."""

    report_date: date
    lab_name: str | None = None
    results: list[ResultIn]
    allow_implausible: bool = False
    source: Literal["manual", "pdf"] = "manual"


class ChatIn(BaseModel):
    """Body for one chat question, with context carried from the previous turn."""

    question: str
    use_ai: bool = False
    prior_intents: list[str] = []
    prior_tests: list[str] = []


# --- Meta ---------------------------------------------------------------------
@app.get("/api/config")
def get_config() -> dict:
    """Tell the UI whether AI features are available and the upload size limit."""
    return {
        "ai_available": bool(config.groq_api_key()),
        "upload_max_mb": config.UPLOAD_MAX_MB,
    }


@app.get("/api/tests")
def get_tests() -> list[dict]:
    """List in-scope tests with display names and unit options."""
    return [
        {
            "id": t,
            "name": _test_name(t),
            "unit_variants": kb().get(t, {}).get("unit_variants") or [],
        }
        for t in config.TEST_IDS
    ]


# --- Family -------------------------------------------------------------------
@app.get("/api/members")
def list_members() -> list[dict]:
    """List all family members."""
    with session() as conn:
        return [m.model_dump(mode="json") for m in db.list_members(conn)]


@app.post("/api/members", status_code=201)
def create_member(body: MemberIn) -> dict:
    """Add a family member and return the new id."""
    with session() as conn:
        try:
            return {"id": db.add_member(conn, FamilyMember(**body.model_dump()))}
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc


@app.delete("/api/members/{member_id}", status_code=204)
def remove_member(member_id: int) -> None:
    """Delete a member with all their reports and results."""
    with session() as conn:
        _require_member(conn, member_id)
        db.delete_member(conn, member_id)


# --- Reports ------------------------------------------------------------------
@app.get("/api/members/{member_id}/reports")
def list_reports(member_id: int) -> list[dict]:
    """List a member's reports (newest first) with their results."""
    with session() as conn:
        _require_member(conn, member_id)
        return [
            {**r, "results": [x.model_dump(mode="json") for x in db.get_report_results(conn, r["id"])]}
            for r in db.list_reports(conn, member_id)
        ]


@app.post("/api/members/{member_id}/reports", status_code=201)
def create_report(member_id: int, body: ReportIn) -> dict:
    """Classify entered values with the rules and save them as a confirmed report."""
    if not body.results:
        raise HTTPException(400, "Enter at least one value.")
    with session() as conn:
        _require_member(conn, member_id)
        results: list[Result] = []
        odd: list[str] = []
        for r in body.results:
            if r.test_id not in config.TEST_IDS:
                raise HTTPException(400, f"Unknown test: {r.test_id}")
            if not is_plausible(r.test_id, r.value):
                odd.append(_test_name(r.test_id))
            tier = classify_value(r.test_id, r.value, r.ref_low, r.ref_high)
            results.append(Result(**r.model_dump(), tier=tier, confirmed=True))
        if odd and not body.allow_implausible:
            raise HTTPException(
                422, f"These values look implausible: {', '.join(odd)}. Check them or tick the override."
            )
        try:
            report_id = db.add_report(
                conn,
                member_id,
                body.report_date,
                (body.lab_name or "").strip() or None,
                body.source,
                results,
            )
        except (ValueError, sqlite3.IntegrityError) as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"id": report_id}


@app.post("/api/members/{member_id}/reports/extract")
async def extract_uploaded_report(
    member_id: int,
    file: Annotated[UploadFile, File()],
    consent: Annotated[bool, Form()] = False,
) -> dict:
    """Extract a consented, size-limited PDF and return editable rows without saving them."""
    if not consent:
        raise HTTPException(400, "Consent is required before report text is sent to Groq.")
    if not config.groq_api_key():
        raise HTTPException(503, "PDF extraction is unavailable without GROQ_API_KEY.")
    if not file.filename or Path(file.filename).suffix.casefold() != ".pdf":
        raise HTTPException(400, "Choose a PDF file.")

    max_bytes = config.UPLOAD_MAX_MB * 1024 * 1024
    try:
        content = await file.read(max_bytes + 1)
    finally:
        await file.close()
    if len(content) > max_bytes:
        raise HTTPException(413, f"PDFs must be no larger than {config.UPLOAD_MAX_MB} MB.")
    if b"%PDF-" not in content[:1024]:
        raise HTTPException(400, "The selected file is not a valid PDF.")

    with session() as conn:
        _require_member(conn, member_id)

    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as handle:
        handle.write(content)
        path = Path(handle.name)
    try:
        outcome = run_extraction(path)
    finally:
        path.unlink(missing_ok=True)
    return {
        "report": outcome.report.model_dump(mode="json") if outcome.report else None,
        "error": outcome.error,
        "trace": outcome.trace,
    }


@app.delete("/api/reports/{report_id}", status_code=204)
def remove_report(report_id: int) -> None:
    """Delete one report and its results."""
    with session() as conn:
        db.delete_report(conn, report_id)


@app.get("/api/members/{member_id}/history")
def get_all_history(member_id: int) -> dict[str, list[dict]]:
    """Return every test's history (with each report's own range) for charts."""
    with session() as conn:
        _require_member(conn, member_id)
        return {t: db.get_history(conn, member_id, t) for t in config.TEST_IDS}


# --- Chat ---------------------------------------------------------------------
@app.post("/api/members/{member_id}/chat")
def chat(member_id: int, body: ChatIn) -> dict:
    """Answer one question with the safe agent; AI wording only if requested and available."""
    with session() as conn:
        _require_member(conn, member_id)
        reply = ask_agent(
            conn,
            member_id,
            body.question,
            use_ai=body.use_ai and bool(config.groq_api_key()),
            prior_intents=body.prior_intents,
            prior_tests=body.prior_tests,
            entries=kb(),
        )
        return asdict(reply)


@app.post("/api/members/{member_id}/chat/stream")
def stream_chat(member_id: int, body: ChatIn) -> StreamingResponse:
    """Stream status and the safety-checked final reply as newline-delimited JSON."""
    with session() as conn:
        _require_member(conn, member_id)

    def events() -> Iterator[str]:
        yield json.dumps({"type": "status", "text": "Checking your saved results..."}) + "\n"
        try:
            with session() as conn:
                _require_member(conn, member_id)
                reply = ask_agent(
                    conn,
                    member_id,
                    body.question,
                    use_ai=body.use_ai and bool(config.groq_api_key()),
                    prior_intents=body.prior_intents,
                    prior_tests=body.prior_tests,
                    entries=kb(),
                )
        except HTTPException as exc:
            yield json.dumps({"type": "error", "message": exc.detail}, ensure_ascii=False) + "\n"
            return
        for offset in range(0, len(reply.text), 32):
            yield json.dumps(
                {"type": "chunk", "text": reply.text[offset : offset + 32]}, ensure_ascii=False
            ) + "\n"
        yield json.dumps({"type": "done", "reply": asdict(reply)}, ensure_ascii=False) + "\n"

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
