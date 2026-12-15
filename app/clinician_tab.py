"""Streamlit tab: one-page, data-only summary across all of a person's reports, downloadable."""

from __future__ import annotations

import re
import sqlite3

import streamlit as st

from labx import db
from labx.clinician import build_summary
from labx.kb.loader import load_entries


def clinician_tab(conn: sqlite3.Connection, member_id: int) -> None:
    """Render the clinician summary for the selected person with a download button."""
    member = next((m for m in db.list_members(conn) if m.id == member_id), None)
    if member is None:
        return
    st.caption("Data-only view across all saved reports. No diagnosis or advice.")
    summary = build_summary(conn, member, load_entries())
    st.markdown(summary)
    slug = re.sub(r"[^A-Za-z0-9]+", "_", member.name).strip("_") or "person"
    st.download_button(
        "Download summary (.md)", summary, file_name=f"labx_summary_{slug}.md", mime="text/markdown"
    )
