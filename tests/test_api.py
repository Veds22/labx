"""Tests for React API PDF extraction, report persistence and streamed chat replies."""

import json
from dataclasses import asdict
from datetime import date

import api
import pytest
from fastapi.testclient import TestClient

from labx import config, db
from labx.extraction.pipeline import ExtractionOutcome
from labx.graph import AgentReply
from labx.models import ExtractedReport, ExtractedResult, FamilyMember


@pytest.fixture
def api_client(tmp_path, monkeypatch):
    """Provide an isolated API database and one family member."""
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "api.db")
    with api.session() as conn:
        member_id = db.add_member(conn, FamilyMember(name="Asha"))
    with TestClient(api.app) as client:
        yield client, member_id


def test_pdf_extraction_requires_consent_and_returns_review_rows(api_client, monkeypatch):
    """Extraction requires consent and returns editable rows without saving a report."""
    client, member_id = api_client
    monkeypatch.setattr(config, "groq_api_key", lambda: "test-key")
    monkeypatch.setattr(
        api,
        "run_extraction",
        lambda _path: ExtractionOutcome(
            report=ExtractedReport(
                report_date=date(2026, 1, 10),
                lab_name="Lab",
                results=[
                    ExtractedResult(
                        raw_name="ALT",
                        test_id="alt",
                        value=32,
                        unit="U/L",
                        ref_low=0,
                        ref_high=40,
                    )
                ],
            ),
            trace=["read: ok", "normalize: 0 row(s) flagged"],
        ),
    )
    path = f"/api/members/{member_id}/reports/extract"
    upload = {"file": ("report.pdf", b"%PDF-test", "application/pdf")}

    denied = client.post(path, files=upload, data={"consent": "false"})
    assert denied.status_code == 400
    extracted = client.post(path, files=upload, data={"consent": "true"})
    assert extracted.status_code == 200
    body = extracted.json()
    assert body["report"]["results"][0]["test_id"] == "alt"
    assert body["trace"] and body["error"] is None
    with api.session() as conn:
        assert db.list_reports(conn, member_id) == []


def test_pdf_extraction_rejects_bad_files_and_oversize_uploads(api_client, monkeypatch):
    """Only valid, size-limited PDF uploads reach the extraction pipeline."""
    client, member_id = api_client
    monkeypatch.setattr(config, "groq_api_key", lambda: "test-key")
    path = f"/api/members/{member_id}/reports/extract"
    invalid = client.post(
        path,
        files={"file": ("report.txt", b"not a pdf", "text/plain")},
        data={"consent": "true"},
    )
    assert invalid.status_code == 400

    monkeypatch.setattr(config, "UPLOAD_MAX_MB", 1)
    oversized = client.post(
        path,
        files={"file": ("report.pdf", b"%PDF-" + b"x" * (1024 * 1024), "application/pdf")},
        data={"consent": "true"},
    )
    assert oversized.status_code == 413


def test_report_api_preserves_pdf_source(api_client):
    """A reviewed PDF report is stored with its source visible to the UI."""
    client, member_id = api_client
    response = client.post(
        f"/api/members/{member_id}/reports",
        json={
            "report_date": "2026-01-10",
            "lab_name": "Lab",
            "results": [
                {"test_id": "alt", "value": 32, "unit": "U/L", "ref_low": 0, "ref_high": 40}
            ],
            "source": "pdf",
        },
    )
    assert response.status_code == 201
    reports = client.get(f"/api/members/{member_id}/reports").json()
    assert reports[0]["source"] == "pdf"


def test_chat_stream_emits_status_chunks_and_complete_reply(api_client, monkeypatch):
    """The stream exposes progress, answer chunks and the validated reply metadata."""
    client, member_id = api_client
    reply = AgentReply(kind="answer", text="A checked response.", mode="direct")
    monkeypatch.setattr(api, "ask_agent", lambda *args, **kwargs: reply)
    response = client.post(
        f"/api/members/{member_id}/chat/stream",
        json={"question": "What was my ALT?", "use_ai": False},
    )
    events = [json.loads(line) for line in response.text.splitlines()]
    assert events[0]["type"] == "status"
    assert "".join(event["text"] for event in events if event["type"] == "chunk") == reply.text
    assert events[-1] == {"type": "done", "reply": asdict(reply)}
