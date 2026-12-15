"""LangGraph agent: rules decide how to handle a question; the model only helps at the edges.

guard -> understand -> decide -> execute (1 step, or several) | ask | fallback
execute -> compose -> [phrase -> check (retry once)] -> finalize
"""

from __future__ import annotations

import operator
import sqlite3
from dataclasses import dataclass, field
from typing import Annotated, Literal, TypedDict

from langgraph.graph import END, START, StateGraph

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


def build_graph(deps: Deps):
    """Build and compile the agent graph around a set of dependencies."""

    def guard_node(state: AgentState) -> dict:
        refusal = safety.check_user_prompt(state["question"])
        note = f"safety check: redirected ({refusal.category})" if refusal else "safety check: ok"
        return {"refusal": refusal, "trace": [note]}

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
        decision = planner.decide(
            state["parsed"],
            member_names=deps.member_names,
            n_reports=state["n_reports"],
            tests_with_data=state["tests_with_data"],
            test_names=deps.test_names,
        )
        detail = f" with {len(decision.steps)} step(s)" if decision.route == "execute" else ""
        return {"decision": decision, "trace": [f"decision: {decision.route}{detail}"]}

    def fallback_node(state: AgentState) -> dict:
        parsed = state["parsed"]
        ask_again = planner.Decision("ask", text=planner.REPHRASE_TEXT)
        if not state.get("use_ai"):
            return {"decision": ask_again, "trace": ["not understood; AI planner is off"]}
        plan = planner.plan_with_llm(state["question"])
        if plan is None:
            return {"decision": ask_again, "trace": ["AI planner gave no usable plan"]}
        if plan.action == "refuse":
            refuse = planner.Decision("refuse", text=planner.OUT_OF_SCOPE_TEXT)
            return {"decision": refuse, "trace": ["AI planner: out of scope"]}
        if plan.action == "ask":
            text = (plan.question or "").strip()[:240]
            if not text or safety.check_generated_text(text):
                text = planner.REPHRASE_TEXT
            return {"decision": planner.Decision("ask", text=text), "trace": ["AI planner: asking"]}
        name = deps.member_names.get(parsed.member_id, "this person")
        steps, inform, notes = planner.apply_data_rules(plan.steps, state["n_reports"], name)
        if inform:
            return {
                "decision": planner.Decision("ask", text=inform),
                "trace": ["AI plan needs data"],
            }
        decision = planner.Decision(
            "execute",
            steps=steps,
            notes=notes,
            intents=list(dict.fromkeys(s.tool for s in steps)),
            source="ai",
        )
        return {"decision": decision, "trace": [f"AI planner: {len(steps)} step(s)"]}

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
        ctx = tools.ToolContext(deps.conn, state["parsed"].member_id, deps.entries)
        facts = [tools.run_step(ctx, step) for step in steps]
        return {
            "facts": facts,
            "attempts": 0,
            "trace": [f"ran: {_label([s.label() for s in steps])}"],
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
        parts = list(dict.fromkeys(parsed.notes + decision.notes))  # decide() copies parse notes
        if explain.has_data(facts):
            parts.insert(0, f"For {deps.member_names.get(parsed.member_id, 'this person')}:")
        body = state["phrased"] if ai_ok else state["draft"]
        parts += [body, explain.sources_block(facts), explain.footer(facts)]
        text = "\n\n".join(p for p in parts if p)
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
        return "scope_deflect" if state.get("scope") in guard.BLOCKED else "understand"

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
        ("deflect", deflect_node),
        ("scope", scope_node),
        ("scope_deflect", scope_deflect_node),
        ("understand", understand_node),
        ("decide", decide_node),
        ("fallback", fallback_node),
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
        "scope", after_scope, {"scope_deflect": "scope_deflect", "understand": "understand"}
    )
    graph.add_edge("understand", "decide")
    graph.add_conditional_edges(
        "decide",
        lambda s: s["decision"].route,
        {"execute": "execute", "ask": "ask", "fallback": "fallback"},
    )
    graph.add_conditional_edges(
        "fallback",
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
