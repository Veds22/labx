"""Streamlit tab: ask in plain language; the agent answers, splits the question up, or asks back."""

from __future__ import annotations

import sqlite3

import streamlit as st

from labx.config import groq_api_key
from labx.graph import AgentReply, ask_agent

HISTORY_KEY, PRIOR_KEY, QUEUE_KEY = "agent_history", "agent_prior", "agent_queued"
EXAMPLES = (
    "What was my latest ALT?",
    "What does my albumin mean and how has it changed?",
    "Give me an overview",
    "What should I ask my doctor?",
)
MODE_TEXT = {
    "direct": "Straightforward question: ran one lookup.",
    "decomposed": "Compound question: split into simple steps.",
    "ai_planned": "Unusual question: the AI planned the steps, the same safe tools ran them.",
    "asked": "More information was needed, so I asked.",
    "refused": "Not something I can answer; I gave the standard reply.",
}


def _history() -> list[dict]:
    """Return this session's chat messages."""
    return st.session_state.setdefault(HISTORY_KEY, [])


def _run(conn: sqlite3.Connection, member_id: int | None, prompt: str, use_ai: bool) -> None:
    """Send a prompt to the agent and add both messages to the history."""
    prior = st.session_state.get(PRIOR_KEY, {"intents": [], "tests": []})
    reply = ask_agent(
        conn,
        member_id,
        prompt,
        use_ai=use_ai,
        prior_intents=prior["intents"],
        prior_tests=prior["tests"],
    )
    if reply.kind != "refuse":
        st.session_state[PRIOR_KEY] = {"intents": reply.intents, "tests": reply.tests}
    history = _history()
    history.append({"role": "user", "content": prompt})
    history.append({"role": "assistant", "content": reply.text, "reply": reply})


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
    st.caption(
        "Ask in plain language. Simple questions are answered directly, bigger ones are split "
        "into steps, and unclear ones get a question back. Informational only."
    )
    use_ai = st.checkbox(
        "Use AI for harder questions and friendlier wording "
        "(sends your question and values to Groq)",
        key="agent_use_ai",
        disabled=not groq_api_key(),
        help="Off by default. Answers always come from your saved results and the sourced KB.",
    ) and bool(groq_api_key())
    if st.button("Clear chat"):
        st.session_state.pop(HISTORY_KEY, None)
        st.session_state.pop(PRIOR_KEY, None)
        st.rerun()

    queued = st.session_state.pop(QUEUE_KEY, None)
    if queued:
        _run(conn, member_id, queued, use_ai)

    history = _history()
    if not history:
        st.write("Try one of these:")
        for i, example in enumerate(EXAMPLES):
            st.button(example, key=f"example_{i}", on_click=_queue, args=(example,))
    for entry in history:
        with st.chat_message(entry["role"]):
            st.markdown(entry["content"])
            if entry.get("reply"):
                _details(entry["reply"])
    last = history[-1].get("reply") if history else None
    if last and last.kind == "ask" and last.options:
        st.write("Pick one:")
        for i, option in enumerate(last.options):
            key = f"option_{len(history)}_{i}"
            st.button(option, key=key, on_click=_queue, args=(option,))

    prompt = st.chat_input("Ask about your results")
    if prompt:
        _run(conn, member_id, prompt, use_ai)
        st.rerun()
