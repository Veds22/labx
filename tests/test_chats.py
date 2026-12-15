"""Tests for chat storage and cascade deletes."""

from labx import db
from labx.models import FamilyMember


def test_chat_roundtrip_and_cascade():
    """Messages persist per chat and vanish when the member is deleted."""
    conn = db.connect(":memory:")
    db.init_db(conn)
    mid = db.add_member(conn, FamilyMember(name="Asha"))
    cid = db.create_chat(conn, mid, "ALT questions")
    db.add_message(conn, cid, "user", "What was my ALT?")
    db.add_message(conn, cid, "assistant", "ALT: 36 U/L")
    db.set_chat_summary(conn, cid, "Asks about ALT.", 1)
    assert [m["role"] for m in db.list_messages(conn, cid)] == ["user", "assistant"]
    assert db.list_chats(conn, mid)[0]["n_messages"] == 2
    assert db.get_chat_summary(conn, cid)["summary"] == "Asks about ALT."
    db.delete_member(conn, mid)
    assert db.list_chats(conn, mid) == []
    assert db.list_messages(conn, cid) == [] and db.get_chat_summary(conn, cid) is None
