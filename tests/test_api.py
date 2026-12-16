"""Tests for React API PDF extraction, report persistence and streamed chat replies."""

import json
from dataclasses import asdict
from datetime import date

import api
import pytest
from fastapi.testclient import TestClient

from labx import config, db
from labx.chat_store import reply_to_meta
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

    def fake_stream(*_args, **_kwargs):
        yield "chunk", "A checked "
        yield "chunk", "response."
        yield "done", reply

    monkeypatch.setattr(api, "stream_agent", fake_stream)
    response = client.post(
        f"/api/members/{member_id}/chat/stream",
        json={"question": "What was my ALT?", "use_ai": False},
    )
    events = [json.loads(line) for line in response.text.splitlines()]
    assert events[0]["type"] == "status"
    assert "".join(event["text"] for event in events if event["type"] == "chunk") == reply.text
    chat_id = events[-1]["chat_id"]
    assert events[-1] == {"type": "done", "reply": asdict(reply), "chat_id": chat_id}
    chats = client.get(f"/api/members/{member_id}/chats").json()
    assert chats[0]["id"] == chat_id and chats[0]["title"] == "What was my ALT?"
    restored = client.get(f"/api/members/{member_id}/chats/{chat_id}").json()
    assert [message["role"] for message in restored["messages"]] == ["user", "assistant"]
    assert restored["messages"][1]["reply"] == asdict(reply)


def test_chat_history_is_member_scoped(api_client):
    """Saved chat messages and reply metadata can be loaded for their owning member."""
    client, member_id = api_client
    with api.session() as conn:
        chat_id = db.create_chat(conn, member_id, "ALT questions")
        db.add_message(conn, chat_id, "user", "What was my ALT?")
        reply = AgentReply(kind="answer", text="ALT is 36 U/L.", mode="direct")
        db.add_message(conn, chat_id, "assistant", reply.text, reply_to_meta(reply))

    chats = client.get(f"/api/members/{member_id}/chats")
    messages = client.get(f"/api/members/{member_id}/chats/{chat_id}")

    assert chats.json() == [{"id": chat_id, "title": "ALT questions", "n_messages": 2}]
    assert messages.json()["messages"][1]["reply"] == asdict(reply)
    other_member_id = client.post("/api/members", json={"name": "Ravi"}).json()["id"]
    assert client.get(
        f"/api/members/{other_member_id}/chats/{chat_id}"
    ).status_code == 404


def test_family_routes_scope_members_and_cascade_data(api_client):
    """Family member listing is scoped, and deleting a family removes its records."""
    client, existing_member_id = api_client
    family_response = client.post("/api/families", json={"name": "Ravi family"})
    assert family_response.status_code == 201
    family_id = family_response.json()["id"]

    member_response = client.post(
        f"/api/families/{family_id}/members",
        json={"name": "Ravi", "relation": "Self"},
    )
    assert member_response.status_code == 201
    member_id = member_response.json()["id"]
    family_members = client.get(f"/api/families/{family_id}/members")
    assert [member["id"] for member in family_members.json()] == [member_id]
    assert existing_member_id not in [member["id"] for member in family_members.json()]

    report_response = client.post(
        f"/api/members/{member_id}/reports",
        json={
            "report_date": "2026-01-10",
            "results": [{"test_id": "alt", "value": 32, "unit": "U/L"}],
        },
    )
    assert report_response.status_code == 201
    with api.session() as conn:
        chat_id = db.create_chat(conn, member_id, "ALT")
        db.add_message(conn, chat_id, "user", "Show my ALT")

    deleted = client.delete(f"/api/families/{family_id}")
    assert deleted.status_code == 204
    assert client.get(f"/api/members/{member_id}/reports").status_code == 404
    assert client.get(f"/api/members/{existing_member_id}/reports").status_code == 200
    with api.session() as conn:
        assert db.list_chats(conn, member_id) == []


def test_chat_stream_continues_saved_context(api_client, monkeypatch):
    """Continuing a saved chat restores its follow-up routing context and appends messages."""
    client, member_id = api_client
    with api.session() as conn:
        chat_id = db.create_chat(conn, member_id, "ALT trend")
        previous = AgentReply(
            kind="answer",
            text="ALT trend.",
            mode="direct",
            intents=["trend"],
            tests=["alt"],
        )
        db.add_message(conn, chat_id, "user", "Show my ALT trend")
        db.add_message(conn, chat_id, "assistant", previous.text, reply_to_meta(previous))

    captured = {}
    reply = AgentReply(kind="answer", text="Continued answer.", mode="direct")

    def fake_stream(*_args, **kwargs):
        captured.update(kwargs)
        yield "done", reply

    monkeypatch.setattr(api, "stream_agent", fake_stream)
    response = client.post(
        f"/api/members/{member_id}/chat/stream",
        json={"question": "What about now?", "chat_id": chat_id, "use_ai": False},
    )

    assert response.status_code == 200
    assert captured["prior_intents"] == ["trend"] and captured["prior_tests"] == ["alt"]
    assert "assistant: ALT trend." in captured["history"]
    restored = client.get(f"/api/members/{member_id}/chats/{chat_id}").json()
    assert [message["role"] for message in restored["messages"]] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]
