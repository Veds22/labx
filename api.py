"""FastAPI layer that exposes the labx core (family, reports, history, chat agent) to the web UI."""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import asdict
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from labx import config, db, memory
from labx.chat_store import build_context, prior_context, reply_from_meta, reply_to_meta
from labx.classify import classify_value, is_plausible
from labx.extraction.pipeline import run_extraction
from labx.graph import AgentReply, ask_agent, stream_agent
from labx.kb.loader import load_entries
from labx.models import FamilyMember, Result

def _cors_origins() -> list[str]:
    """Return dev origins plus any comma-separated origins in LABX_CORS_ORIGINS."""
    extra = [o.strip() for o in os.getenv("LABX_CORS_ORIGINS", "").split(",") if o.strip()]
    return ["http://localhost:5173", "http://127.0.0.1:5173", *extra]


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Seed the synthetic demo family on first start when LABX_SEED_DEMO=1 and the DB is empty."""
    if os.getenv("LABX_SEED_DEMO") == "1":
        sys.path.insert(0, str(config.ROOT_DIR / "evals"))
        from seed_demo import seed

        with session() as conn:
            if not db.list_members(conn):
                seed(conn)
    yield


app = FastAPI(
    title="labx API", description="Informational only. Not a diagnosis.", lifespan=lifespan
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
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


def _require_chat(conn: sqlite3.Connection, member_id: int, chat_id: int) -> dict:
    """Return a chat owned by the requested member, or raise 404."""
    chat = next((item for item in db.list_chats(conn, member_id) if item["id"] == chat_id), None)
    if chat is None:
        raise HTTPException(404, "Chat not found")
    return chat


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


class FamilyIn(BaseModel):
    """Body for creating a named family."""

    name: str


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
    chat_id: int | None = None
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
@app.get("/api/families")
def list_families() -> list[dict]:
    """List named families and their member counts."""
    with session() as conn:
        return db.list_families(conn)


@app.post("/api/families", status_code=201)
def create_family(body: FamilyIn) -> dict:
    """Create a named family."""
    with session() as conn:
        try:
            return {"id": db.create_family(conn, body.name)}
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc


@app.delete("/api/families/{family_id}", status_code=204)
def remove_family(family_id: int) -> None:
    """Delete a family and all of its members, reports and chats."""
    with session() as conn:
        if not any(f["id"] == family_id for f in db.list_families(conn)):
            raise HTTPException(404, "Family not found")
        db.delete_family(conn, family_id)


@app.get("/api/families/{family_id}/members")
def list_family_members(family_id: int) -> list[dict]:
    """List only the members assigned to a family."""
    with session() as conn:
        if not any(f["id"] == family_id for f in db.list_families(conn)):
            raise HTTPException(404, "Family not found")
        return [member.model_dump(mode="json") for member in db.list_family_members(conn, family_id)]


@app.post("/api/families/{family_id}/members", status_code=201)
def create_family_member(family_id: int, body: MemberIn) -> dict:
    """Add a member to a family."""
    with session() as conn:
        if not any(f["id"] == family_id for f in db.list_families(conn)):
            raise HTTPException(404, "Family not found")
        try:
            member_id = db.add_member(conn, FamilyMember(**body.model_dump()), family_id=family_id)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"id": member_id}


@app.delete("/api/families/{family_id}/members/{member_id}", status_code=204)
def remove_family_member(family_id: int, member_id: int) -> None:
    """Delete one member only if they belong to the requested family."""
    with session() as conn:
        if not any(
            member.id == member_id for member in db.list_family_members(conn, family_id)
        ):
            raise HTTPException(404, "Family member not found")
        db.delete_member(conn, member_id)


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
@app.get("/api/members/{member_id}/chats")
def list_chats(member_id: int) -> list[dict]:
    """List a member's saved conversations."""
    with session() as conn:
        _require_member(conn, member_id)
        return db.list_chats(conn, member_id)


@app.get("/api/members/{member_id}/chats/{chat_id}")
def get_chat(member_id: int, chat_id: int) -> dict:
    """Load a saved conversation, including its restorable assistant replies."""
    with session() as conn:
        _require_member(conn, member_id)
        _require_chat(conn, member_id, chat_id)
        messages = db.list_messages(conn, chat_id)
        return {
            "id": chat_id,
            "messages": [
                {
                    "id": message["id"],
                    "chat_id": message["chat_id"],
                    "role": message["role"],
                    "content": message["content"],
                    "reply": (
                        asdict(reply)
                        if message["role"] == "assistant"
                        and (reply := reply_from_meta(message["content"], message["meta_json"]))
                        else None
                    ),
                }
                for message in messages
            ],
        }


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
    """Stream a checked answer and persist the conversation as newline-delimited JSON."""
    with session() as conn:
        _require_member(conn, member_id)

    def events() -> Iterator[str]:
        use_ai = body.use_ai and bool(config.groq_api_key())
        status = (
            "Resuming chat and planning your answer..."
            if use_ai
            else "Resuming chat and checking saved results..."
        )
        yield json.dumps({"type": "status", "text": status}) + "\n"
        try:
            with session() as conn:
                _require_member(conn, member_id)
                chat_id = body.chat_id
                if chat_id is None:
                    chat_id = db.create_chat(conn, member_id)
                else:
                    _require_chat(conn, member_id, chat_id)
                messages = db.list_messages(conn, chat_id)
                if not messages:
                    db.rename_chat(conn, chat_id, body.question.strip()[:40] or "New chat")
                if use_ai:
                    memory.update_chat_summary(conn, chat_id)
                summary = db.get_chat_summary(conn, chat_id)
                prior = prior_context(messages)
                if not prior["intents"] and not prior["tests"]:
                    prior = {"intents": body.prior_intents, "tests": body.prior_tests}
                history = build_context(summary["summary"] if summary else None, messages)
                db.add_message(conn, chat_id, "user", body.question)
                for event_type, payload in stream_agent(
                    conn,
                    member_id,
                    body.question,
                    use_ai=use_ai,
                    prior_intents=prior["intents"],
                    prior_tests=prior["tests"],
                    entries=kb(),
                    history=history,
                ):
                    if event_type in ("chunk", "final_chunk"):
                        if not isinstance(payload, str):
                            raise TypeError("Chat stream chunk must be text.")
                        yield json.dumps(
                            {"type": event_type, "text": payload}, ensure_ascii=False
                        ) + "\n"
                    else:
                        if not isinstance(payload, AgentReply):
                            raise TypeError("Chat stream completion must contain an agent reply.")
                        db.add_message(
                            conn,
                            chat_id,
                            "assistant",
                            payload.text,
                            reply_to_meta(payload),
                        )
                        yield json.dumps(
                            {
                                "type": "done",
                                "reply": asdict(payload),
                                "chat_id": chat_id,
                            },
                            ensure_ascii=False,
                        ) + "\n"
        except HTTPException as exc:
            yield json.dumps({"type": "error", "message": exc.detail}, ensure_ascii=False) + "\n"

    return StreamingResponse(
        events(),
        media_type="application/x-ndjson",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# --- Built React app (same origin as the API, so no CORS needed in production) ---
_DIST = config.ROOT_DIR / "frontend" / "dist"
if _DIST.is_dir():
    app.mount("/", StaticFiles(directory=_DIST, html=True), name="web")
