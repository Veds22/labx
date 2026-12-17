"""LangGraph agent: an optional AI planner selects safe tools; rules remain the fallback.

guard -> [scope -> plan] -> understand -> decide -> tools | ask
tools -> compose -> [phrase -> check (retry once)] -> finalize
"""

from __future__ import annotations

import json
import operator
import sqlite3
from collections.abc import Iterator
from dataclasses import dataclass, field
from threading import RLock
from typing import Annotated, Literal, TypedDict

from langchain_core.messages import AIMessage
from langchain_core.tools import StructuredTool
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from labx import config, db, explain, guard, llm, planner, safety, tools
from labx.config import TEST_IDS
from labx.kb.loader import load_entries
from labx.models import FamilyMember

EMPTY_TEXT = 'Ask me about a test, for example "What was my latest ALT?" or "Give me an overview".'


@dataclass
class AgentReply:
    """What the app shows: the text, how it was handled, and any choices to offer."""

    kind: Literal["answer", "ask", "refuse"]
    text: str
    mode: str  # direct | decomposed | ai_planned | asked | refused
    steps: list[str] = field(default_factory=list)
    options: list[str] = field(default_factory=list)
    intents: list[str] = field(default_factory=list)
    tests: list[str] = field(default_factory=list)
    member_id: int | None = None
    ai_used: bool = False
    trace: list[str] = field(default_factory=list)


class AgentState(TypedDict, total=False):
    """Typed state passed between graph nodes."""

    question: str
    member_id: int | None
    use_ai: bool
    history: str
    scope: str
    prior_intents: list[str]
    prior_tests: list[str]
    refusal: safety.Redirect | None
    plan: planner.Plan | None
    parsed: planner.Parsed
    n_reports: int
    tests_with_data: list[str]
    decision: planner.Decision
    facts: list[dict]
    draft: str
    phrased: str | None
    attempts: int
    violations: list[str]
    ai_ok: bool
    reply: AgentReply
    trace: Annotated[list[str], operator.add]


@dataclass
class Deps:
    """Everything the nodes need besides the state."""

    conn: sqlite3.Connection
    entries: dict[str, dict]
    members: list[FamilyMember]

    @property
    def member_names(self) -> dict[int, str]:
        """Map member ids to names."""
        return {m.id: m.name for m in self.members if m.id is not None}

    @property
    def test_names(self) -> dict[str, str]:
        """Map test ids to canonical names."""
        return {t: (self.entries.get(t) or {}).get("canonical_name") or t for t in TEST_IDS}


def _label(items: list[str]) -> str:
    """Join items for the trace, or say none."""
    return ", ".join(items) if items else "none"


def _answer_text(
    deps: Deps, facts: list[dict], decision: planner.Decision, parsed: planner.Parsed, body: str
) -> str:
    """Render the checked template structure around an answer body."""
    parts = list(dict.fromkeys(parsed.notes + decision.notes))
    if explain.has_data(facts):
        parts.insert(0, f"For {deps.member_names.get(parsed.member_id, 'this person')}:")
    parts += [body, explain.sources_block(facts), explain.footer(facts)]
    return "\n\n".join(part for part in parts if part)


def build_graph(deps: Deps):
    """Build and compile the agent graph around a set of dependencies."""

    def build_agent_tool(tool_name: tools.ToolName) -> StructuredTool:
        """Create a LangGraph tool that executes one validated local lookup."""

        def run(member_id: int, test_id: str | None = None) -> str:
            step = tools.Step(tool=tool_name, test_id=test_id)
            ctx = tools.ToolContext(deps.conn, member_id, deps.entries)
            with tool_lock:
                return json.dumps(tools.run_step(ctx, step))

        return StructuredTool.from_function(
            func=run,
            name=tool_name,
            description=f"Run the read-only {tool_name} lookup for a family member.",
        )

    tool_node = ToolNode(
        [build_agent_tool(tool_name) for tool_name in tools.TOOL_NAMES],
        handle_tool_errors=False,
    )
    tool_lock = RLock()

    def guard_node(state: AgentState) -> dict:
        refusal = safety.check_user_prompt(state["question"])
        note = f"safety check: redirected ({refusal.category})" if refusal else "safety check: ok"
        return {"refusal": refusal, "trace": [note]}

    def plan_node(state: AgentState) -> dict:
        plan = planner.plan_with_llm(state["question"])
        detail = "usable plan" if plan else "no usable plan; using rules"
        return {"plan": plan, "trace": [f"AI planner: {detail}"]}

    def deflect_node(state: AgentState) -> dict:
        refusal = state["refusal"]
        reply = AgentReply("refuse", refusal.message, "refused", trace=state["trace"])
        return {"reply": reply}

    def scope_node(state: AgentState) -> dict:
        label = guard.classify_scope(state["question"])
        return {"scope": label, "trace": [f"AI scope check: {label}"]}

    def scope_deflect_node(state: AgentState) -> dict:
        text = guard.redirect_text(state["scope"])
        return {"reply": AgentReply("refuse", text, "refused", trace=state["trace"])}

    def understand_node(state: AgentState) -> dict:
        parsed = planner.parse_question(
            state["question"],
            deps.entries,
            deps.members,
            state.get("member_id"),
            state.get("prior_intents", []),
            state.get("prior_tests", []),
        )
        n_reports, with_data = 0, []
        if parsed.member_id is not None:
            n_reports = len(db.list_reports(deps.conn, parsed.member_id))
            with_data = [t for t in TEST_IDS if db.get_history(deps.conn, parsed.member_id, t)]
        line = f"understood: tests={_label(parsed.tests)}; intents={_label(parsed.intents)}"
        return {
            "parsed": parsed,
            "n_reports": n_reports,
            "tests_with_data": with_data,
            "trace": [line],
        }

    def decide_node(state: AgentState) -> dict:
        plan = state.get("plan")
        parsed = state["parsed"]
        if plan is None:
            decision = planner.decide(
                parsed,
                member_names=deps.member_names,
                n_reports=state["n_reports"],
                tests_with_data=state["tests_with_data"],
                test_names=deps.test_names,
            )
            if decision.route == "fallback":
                decision = planner.Decision("ask", text=planner.REPHRASE_TEXT)
        elif plan.action == "refuse":
            decision = planner.Decision("refuse", text=planner.OUT_OF_SCOPE_TEXT, source="ai")
        elif plan.action == "ask":
            text = (plan.question or "").strip()[:240]
            if not text or safety.check_generated_text(text):
                text = planner.REPHRASE_TEXT
            decision = planner.Decision("ask", text=text, source="ai")
        elif parsed.ambiguous_members:
            options = [deps.member_names[i] for i in parsed.ambiguous_members]
            decision = planner.Decision(
                "ask", text="Which family member do you mean?", options=options
            )
        elif parsed.member_id is None:
            decision = planner.Decision(
                "ask", text="Please pick or add a family member in the sidebar first."
            )
        else:
            name = deps.member_names.get(parsed.member_id, "this person")
            steps, inform, notes = planner.apply_data_rules(
                plan.steps, state["n_reports"], name
            )
            if inform:
                decision = planner.Decision("ask", text=inform)
            else:
                decision = planner.Decision(
                    "execute",
                    steps=steps,
                    notes=notes,
                    intents=list(dict.fromkeys(step.tool for step in steps)),
                    source="ai",
                )
        detail = f" with {len(decision.steps)} step(s)" if decision.route == "execute" else ""
        source = "AI planner" if decision.source == "ai" else "rules"
        return {"decision": decision, "trace": [f"{source} decision: {decision.route}{detail}"]}

    def ask_node(state: AgentState) -> dict:
        decision, parsed = state["decision"], state.get("parsed")
        refused = decision.route == "refuse"
        reply = AgentReply(
            "refuse" if refused else "ask",
            decision.text or planner.REPHRASE_TEXT,
            "refused" if refused else "asked",
            options=decision.options,
            intents=decision.intents,
            tests=parsed.tests if parsed else [],
            member_id=parsed.member_id if parsed else None,
            trace=state["trace"],
        )
        return {"reply": reply}

    def execute_node(state: AgentState) -> dict:
        steps = state["decision"].steps
        member_id = state["parsed"].member_id
        if member_id is None:
            raise ValueError("Cannot execute agent tools without a resolved family member.")
        calls = []
        for index, step in enumerate(steps):
            args = {"member_id": member_id}
            if step.test_id is not None:
                args["test_id"] = step.test_id
            calls.append(
                {"name": step.tool, "args": args, "id": f"step-{index}", "type": "tool_call"}
            )
        result = tool_node.invoke({"messages": [AIMessage(content="", tool_calls=calls)]})
        facts = [json.loads(message.content) for message in result["messages"]]
        return {
            "facts": facts,
            "attempts": 0,
            "trace": [f"tool node ran: {_label([s.label() for s in steps])}"],
        }

    def compose_node(state: AgentState) -> dict:
        return {
            "draft": explain.render_body(state["facts"]),
            "trace": ["composed answer from facts"],
        }

    def phrase_node(state: AgentState) -> dict:
        attempts = state.get("attempts", 0) + 1
        try:
            text = explain.phrase_with_llm(state["question"], state["draft"], state.get("history", ""))
        except llm.LLMError:
            return {"phrased": None, "attempts": attempts, "trace": ["AI wording unavailable"]}
        return {"phrased": text, "attempts": attempts}

    def check_node(state: AgentState) -> dict:
        text = state.get("phrased")
        if not text:
            return {"ai_ok": False, "violations": ["no text"]}
        problems = safety.check_generated_text(
            text,
            allowed_numbers=safety.numbers_in(state["draft"]),
            must_include=[explain.TIER_TEXT[t] for t in explain.abnormal_tiers(state["facts"])],
        )
        if not problems and not guard.judge_safe(text):
            problems = ["judge: wording not approved"]
        label = "passed" if not problems else f"failed ({problems[0]})"
        return {"ai_ok": not problems, "violations": problems, "trace": [f"AI wording {label}"]}

    def finalize_node(state: AgentState) -> dict:
        facts, decision, parsed = state["facts"], state["decision"], state["parsed"]
        ai_ok = bool(state.get("ai_ok"))
        trace = list(state["trace"])
        if state.get("use_ai") and not ai_ok:
            trace.append("used the standard template wording")
        body = state["phrased"] if ai_ok else state["draft"]
        text = _answer_text(deps, facts, decision, parsed, body)
        if safety.check_generated_text(text):  # never expected: templates are tested
            text, trace = safety.REFUSAL_MESSAGE, trace + ["final text failed safety; replaced"]
        mode = (
            "ai_planned"
            if decision.source == "ai"
            else ("direct" if len(decision.steps) == 1 else "decomposed")
        )
        reply = AgentReply(
            "answer",
            text,
            mode,
            steps=[s.label() for s in decision.steps],
            intents=decision.intents,
            tests=parsed.tests,
            member_id=parsed.member_id,
            ai_used=ai_ok,
            trace=trace,
        )
        return {"reply": reply}

    def after_guard(state: AgentState) -> str:
        if state.get("refusal"):
            return "deflect"
        return "scope" if state.get("use_ai") else "understand"

    def after_scope(state: AgentState) -> str:
        return "scope_deflect" if state.get("scope") in guard.BLOCKED else "plan"

    def after_compose(state: AgentState) -> str:
        return "phrase" if state.get("use_ai") else "finalize"

    def after_check(state: AgentState) -> str:
        if state.get("ai_ok") or state.get("phrased") is None:
            return "finalize"
        return (
            "phrase" if state.get("attempts", 0) < config.AGENT_MAX_PHRASE_ATTEMPTS else "finalize"
        )

    graph = StateGraph(AgentState)
    for name, node in (
        ("guard", guard_node),
        ("plan", plan_node),
        ("deflect", deflect_node),
        ("scope", scope_node),
        ("scope_deflect", scope_deflect_node),
        ("understand", understand_node),
        ("decide", decide_node),
        ("ask", ask_node),
        ("execute", execute_node),
        ("compose", compose_node),
        ("phrase", phrase_node),
        ("check", check_node),
        ("finalize", finalize_node),
    ):
        graph.add_node(name, node)
    graph.add_edge(START, "guard")
    graph.add_conditional_edges(
        "guard", after_guard, {"deflect": "deflect", "scope": "scope", "understand": "understand"}
    )
    graph.add_conditional_edges(
        "scope", after_scope, {"scope_deflect": "scope_deflect", "plan": "plan"}
    )
    graph.add_edge("plan", "understand")
    graph.add_edge("understand", "decide")
    graph.add_conditional_edges(
        "decide",
        lambda s: s["decision"].route,
        {"execute": "execute", "ask": "ask", "refuse": "ask"},
    )
    graph.add_edge("execute", "compose")
    graph.add_conditional_edges(
        "compose", after_compose, {"phrase": "phrase", "finalize": "finalize"}
    )
    graph.add_edge("phrase", "check")
    graph.add_conditional_edges("check", after_check, {"phrase": "phrase", "finalize": "finalize"})
    for end in ("deflect", "scope_deflect", "ask", "finalize"):
        graph.add_edge(end, END)
    return graph.compile()


def ask_agent(
    conn: sqlite3.Connection,
    member_id: int | None,
    question: str,
    *,
    use_ai: bool = False,
    prior_intents: list[str] | tuple[str, ...] = (),
    prior_tests: list[str] | tuple[str, ...] = (),
    entries: dict[str, dict] | None = None,
    history: str = "",
) -> AgentReply:
    """Answer one question about a family member's saved results."""
    if not question.strip():
        return AgentReply("ask", EMPTY_TEXT, "asked")
    deps = Deps(conn, load_entries() if entries is None else entries, db.list_members(conn))
    result = build_graph(deps).invoke(
        {
            "question": question.strip(),
            "member_id": member_id,
            "use_ai": use_ai,
            "prior_intents": list(prior_intents),
            "prior_tests": list(prior_tests),
            "history": history,
            "trace": [],
        }
    )
    return result["reply"]


def stream_agent(
    conn: sqlite3.Connection,
    member_id: int | None,
    question: str,
    *,
    use_ai: bool = False,
    prior_intents: list[str] | tuple[str, ...] = (),
    prior_tests: list[str] | tuple[str, ...] = (),
    entries: dict[str, dict] | None = None,
    history: str = "",
) -> Iterator[tuple[Literal["chunk", "final_chunk", "done"], str | AgentReply]]:
    """Stream checked template or final reply chunks, then the final reply."""
    if not question.strip():
        yield "done", AgentReply("ask", EMPTY_TEXT, "asked")
        return
    deps = Deps(conn, load_entries() if entries is None else entries, db.list_members(conn))
    graph_input = {
        "question": question.strip(),
        "member_id": member_id,
        "use_ai": use_ai,
        "prior_intents": list(prior_intents),
        "prior_tests": list(prior_tests),
        "history": history,
        "trace": [],
    }
    sent_preview = False
    sent_done = False
    for state in build_graph(deps).stream(graph_input, stream_mode="values"):
        if not use_ai and not sent_preview and "draft" in state:
            preview = _answer_text(
                deps,
                state["facts"],
                state["decision"],
                state["parsed"],
                state["draft"],
            )
            if not safety.check_generated_text(preview):
                sent_preview = True
                for offset in range(0, len(preview), 32):
                    yield "chunk", preview[offset : offset + 32]
        if "reply" in state and not sent_done:
            if not sent_preview:
                reply_text = state["reply"].text
                for offset in range(0, len(reply_text), 32):
                    yield "final_chunk", reply_text[offset : offset + 32]
                sent_preview = True
            yield "done", state["reply"]
            sent_done = True
