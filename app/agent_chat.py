"""Streamlit tab: persistent per-person chats; the agent answers, splits the question, or asks back."""

from __future__ import annotations

import sqlite3

import streamlit as st

from labx import config, db, memory
from labx.chat_store import build_context, prior_context, reply_from_meta, reply_to_meta
from labx.config import groq_api_key
from labx.graph import AgentReply, ask_agent

QUEUE_KEY = "agent_queued"
EXAMPLES = (
    "What was my latest ALT?",
    "What does my albumin mean and how has it changed?",
    "Give me an overview",
    "How is this person doing across all reports?",
    "What should I ask my doctor?",
)
MODE_TEXT = {
    "direct": "Straightforward question: ran one lookup.",
    "decomposed": "Compound question: split into simple steps.",
    "ai_planned": "Unusual question: the AI planned the steps, the same safe tools ran them.",
    "asked": "More information was needed, so I asked.",
    "refused": "Not something I can answer; I gave the standard reply.",
}


def _chat_key(member_id: int) -> str:
    """Return the session key holding the selected chat id for a person."""
    return f"chat_pick_{member_id}"


def _sidebar_chats(conn: sqlite3.Connection, member_id: int) -> int | None:
    """Render the chat list, New chat and Delete chat controls; return the selected chat id."""
    key = _chat_key(member_id)
    st.sidebar.subheader("Chats")
    st.sidebar.button(
        "New chat", on_click=lambda: st.session_state.update({key: db.create_chat(conn, member_id)})
    )
    chats = db.list_chats(conn, member_id)
    if not chats:
        return None
    ids = [c["id"] for c in chats]
    if st.session_state.get(key) not in ids:
        st.session_state[key] = ids[0]
    titles = {c["id"]: f"{c['title']} ({c['n_messages']})" for c in chats}
    chat_id = st.sidebar.selectbox("Chat", ids, key=key, format_func=titles.get)
    with st.sidebar.expander("Delete this chat"):
        confirm = st.checkbox("I understand", key=f"confirm_del_chat_{chat_id}")
        if st.button("Delete chat", disabled=not confirm):
            db.delete_chat(conn, chat_id)
            st.session_state.pop(key, None)
            st.rerun()
    return chat_id


def _run(
    conn: sqlite3.Connection, member_id: int, chat_id: int | None, prompt: str, use_ai: bool
) -> int:
    """Send a prompt to the agent, store both messages in the chat, and return the chat id."""
    if chat_id is None:
        chat_id = db.create_chat(conn, member_id)
        st.session_state[_chat_key(member_id)] = chat_id
    messages = db.list_messages(conn, chat_id)
    if use_ai:
        memory.update_chat_summary(conn, chat_id)
    summary = db.get_chat_summary(conn, chat_id)
    prior = prior_context(messages)
    reply = ask_agent(
        conn, member_id, prompt, use_ai=use_ai,
        prior_intents=prior["intents"], prior_tests=prior["tests"],
        history=build_context(summary["summary"] if summary else None, messages),
    )  # fmt: skip
    if not messages:
        db.rename_chat(conn, chat_id, prompt[:40])
    db.add_message(conn, chat_id, "user", prompt)
    db.add_message(conn, chat_id, "assistant", reply.text, reply_to_meta(reply))
    return chat_id


def _details(reply: AgentReply) -> None:
    """Show how the agent handled a question, for transparency."""
    with st.expander("How I handled this"):
        st.write(MODE_TEXT.get(reply.mode, reply.mode))
        if reply.steps:
            st.write("Steps: " + ", ".join(f"`{s}`" for s in reply.steps))
        if reply.ai_used:
            st.write("The wording was rewritten by AI and passed the safety check.")
        st.caption(" → ".join(reply.trace))


def _queue(prompt: str) -> None:
    """Queue a prompt (from a suggestion button) to run on the next rerun."""
    st.session_state[QUEUE_KEY] = prompt


def chat_tab(conn: sqlite3.Connection, member_id: int | None) -> None:
    """Render the chat tab for the selected family member."""
    if member_id is None:
        return
    st.caption(
        "Ask in plain language. Chats are saved per person. Simple questions are answered "
        "directly, bigger ones are split into steps, and unclear ones get a question back. "
        "Informational only."
    )
    use_ai = st.checkbox(
        "Use AI planner and wording "
        "(sends your question, values and chat context to Groq)",
        key="agent_use_ai",
        disabled=not groq_api_key(),
        help=(
            "When enabled, your question, saved values, recent messages and a summary of older "
            "messages in this chat may be sent to Groq. Answers still come from your saved "
            "results and the sourced KB."
        ),
        value=config.AI_DEFAULT_ENABLED,
    ) and bool(groq_api_key())

    chat_id = _sidebar_chats(conn, member_id)
    queued = st.session_state.pop(QUEUE_KEY, None)
    if queued:
        chat_id = _run(conn, member_id, chat_id, queued, use_ai)

    history = db.list_messages(conn, chat_id) if chat_id else []
    if not history:
        st.write("Try one of these:")
        for i, example in enumerate(EXAMPLES):
            st.button(example, key=f"example_{i}", on_click=_queue, args=(example,))
    last = None
    for entry in history:
        reply = (
            reply_from_meta(entry["content"], entry["meta_json"])
            if entry["role"] == "assistant"
            else None
        )
        with st.chat_message(entry["role"]):
            st.markdown(entry["content"])
            if reply:
                _details(reply)
        last = reply or last
    if (
        history
        and history[-1]["role"] == "assistant"
        and last
        and last.kind == "ask"
        and last.options
    ):
        st.write("Pick one:")
        for i, option in enumerate(last.options):
            st.button(option, key=f"option_{len(history)}_{i}", on_click=_queue, args=(option,))

    prompt = st.chat_input("Ask about your results")
    if prompt:
        _run(conn, member_id, chat_id, prompt, use_ai)
        st.rerun()
