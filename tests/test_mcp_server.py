"""Tests for the MCP all-report tools using a temporary database file."""

from datetime import date

import pytest

from labx import config, db, mcp_server
from labx.classify import classify_value
from labx.models import FamilyMember, Result


@pytest.fixture
def member_id(tmp_path, monkeypatch):
    """Temp DB with one member and two ALT reports, wired into the server."""
    monkeypatch.setattr(config, "DB_PATH", tmp_path / "t.db")
    conn = db.connect(config.DB_PATH)
    db.init_db(conn)
    mid = db.add_member(conn, FamilyMember(name="Asha"))
    for day, value in ((date(2026, 1, 10), 78), (date(2026, 10, 20), 36)):
        row = Result(
            test_id="alt",
            value=value,
            unit="U/L",
            ref_low=0,
            ref_high=40,
            tier=classify_value("alt", value, 0, 40),
            confirmed=True,
        )
        db.add_report(conn, mid, day, "Lab", "manual", [row])
    conn.close()
    return mid


def test_list_reports_and_insights(member_id):
    """Both tools cover all saved reports and return JSON-friendly values."""
    assert mcp_server.list_reports(member_id)["count"] == 2
    fact = mcp_server.get_insights(member_id)
    assert fact["n_reports"] == 2 and fact["rows"][0]["movement"] == "toward"


def test_summary_and_unknown_member(member_id):
    """The summary tool returns Markdown; unknown ids give an error, not a crash."""
    assert "Saved reports: 2" in mcp_server.get_summary(member_id)["markdown"]
    for tool in (mcp_server.list_reports, mcp_server.get_insights, mcp_server.get_summary):
        assert "error" in tool(9999)


def test_server_builds():
    """The server builds with all tools registered."""
    assert mcp_server.build_server() is not None
