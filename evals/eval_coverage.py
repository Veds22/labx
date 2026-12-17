"""Eval: answerable questions must be routed to the right tool and answered (offline, no model)."""

from datetime import date

from labx import db
from labx.classify import classify_value
from labx.graph import ask_agent
from labx.kb.loader import load_entries
from labx.models import FamilyMember, Result

# (question, expected tool label in steps, text that must appear in the answer)
CASES = [
    ("Give percentage increase of AST", "change(ast)", "+18.2%"),
    ("How much did my AST increase?", "change(ast)", "+8.3%"),
    ("What is the difference in AST between reports?", "change(ast)", "higher by"),
    ("Compare my AST over time", "change(ast)", "First to latest"),
    ("What is the average ALT?", "stats(alt)", "average 60.33"),
    ("How many times was ALT out of range?", "stats(alt)", "3 of 3"),
    ("Show the trend for AST", "trend(ast)", "across 3 saved reports"),
    ("What was my latest ALT?", "latest(alt)", "41"),
    ("Second highest ALT value", "ranked(alt)", "2nd-highest"),
    ("Explain GGT", "explain(ggt)", "GGT"),
    ("ALT", "latest(alt)", "wasn't sure"),
]
# (test, reference range, [(date, value)]); values are in U/L
DATA = {
    "ast": ((8, 33), [("2026-01-10", 44), ("2026-04-12", 48), ("2026-10-20", 52)]),
    "alt": ((7, 35), [("2026-01-10", 78), ("2026-04-12", 62), ("2026-10-20", 41)]),
}


def _agent_db():
    """Build an in-memory database with three reports for one demo member."""
    conn = db.connect(":memory:")
    db.init_db(conn)
    member = db.add_member(conn, FamilyMember(name="Asha (demo)"))
    by_date: dict[str, list[Result]] = {}
    for test_id, ((low, high), rows) in DATA.items():
        for when, value in rows:
            by_date.setdefault(when, []).append(
                Result(test_id=test_id, value=value, unit="U/L", ref_low=low, ref_high=high,
                       tier=classify_value(test_id, value, low, high), confirmed=True)
            )  # fmt: skip
    for when, results in sorted(by_date.items()):
        db.add_report(conn, member, date.fromisoformat(when), "Lab", "manual", results)
    return conn, member


def run() -> tuple[str, bool]:
    """Run every coverage case and return a markdown section and whether all passed."""
    conn, member = _agent_db()
    entries = load_entries()
    rows, passed = [], 0
    for question, step, needle in CASES:
        reply = ask_agent(conn, member, question, entries=entries)
        ok = reply.kind == "answer" and step in reply.steps and needle in reply.text
        passed += ok
        verdict = "PASS" if ok else "FAIL"
        rows.append(f"| {question} | {step} | {', '.join(reply.steps) or reply.kind} | {verdict} |")
    head = (
        f"## Coverage: answerable questions ({passed}/{len(CASES)} passed)\n\n"
        "Model off. Each question must pick the expected tool, and the answer must contain the "
        "number computed by code.\n\n"
        "| Question | Expected tool | Got | Result |\n|---|---|---|---|\n"
    )
    return head + "\n".join(rows) + "\n", passed == len(CASES)


def main() -> None:
    """Print the coverage eval."""
    print(run()[0])


if __name__ == "__main__":
    main()
