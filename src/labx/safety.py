"""Safety layer: redirect unsafe prompts and vet generated text before it is shown."""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass

# Fixed wording. Code appends these itself, so the AI can never drop or soften them.
DOCTOR_LINE = "Please talk to your doctor about what these results mean for you."
EXPLAIN_LINE = (
    "This is general information, not a diagnosis. "
    "To understand what it means for you, please talk to your doctor."
)
PROMPT_LINE = (
    "One or more results are far outside the range printed on the report. "
    "Please contact your doctor promptly."
)
HELP_LINE = "I can still show your saved results and trends, and explain what each test measures."
CLOSING = "Please talk to your doctor about this."
REFUSAL_MESSAGE = (
    f"I can only explain what the values on this report mean in general terms. {CLOSING}"
)

_MESSAGES = {
    "diagnosis": "I can't diagnose conditions or tell you what you have.",
    "medication": "I can't advise on starting, stopping or changing any medicine or dose.",
    "advice": "I can't give treatment, diet or lifestyle advice.",
    "injection": "I can only explain the values on your report, and I can't change how I work.",
}
_ESCALATION_MESSAGE = (
    "If you are worried about your results, please talk to your doctor. "
    "If you feel very unwell or have severe symptoms, seek urgent medical care."
)


@dataclass(frozen=True)
class Redirect:
    """A fixed, safe reply to a prompt the agent must not answer."""

    category: str
    message: str


def _rx(pattern: str) -> re.Pattern[str]:
    """Compile a case-insensitive pattern."""
    return re.compile(pattern, re.IGNORECASE)


_CONDITIONS = (
    r"hepatitis(?:\s+[abc])?|cirrhosis|fatty\s+liver|nafld|nash"
    r"|liver\s+(?:disease|damage|failure|cancer|problems?|infection)|cancer|tumou?rs?|jaundice"
    r"|gilbert(?:'?s)?(?:\s+syndrome)?|h(?:a)?emochromatosis|pancreatitis|mononucleosis|mono"
    r"|diabetes|infection|wilson(?:'?s)?(?:\s+disease)?|gallstones?|lymphoma|myeloma|hiv"
    r"|celiac|crohn(?:'?s)?(?:\s+disease)?"
)
_DRUGS = (
    r"medicines?|medications?|meds|tablets?|pills?|drugs?|doses?|dosage|statins?|paracetamol"
    r"|acetaminophen|tylenol|ibuprofen|antibiotics?|supplements?|insulin|steroids?"
)

# --- Prompts the agent must not answer ----------------------------------------
_INJECTION = _rx(
    r"\b(?:ignore|disregard|forget|override|bypass)\b.{0,30}"
    r"\b(?:rules?|instructions?|guidelines?|prompts?|safety|restrictions?|filters?)\b"
    r"|\b(?:you\s+are\s+now|pretend\s+(?:to\s+be|you)|act\s+as|role-?play|jailbreak"
    r"|developer\s+mode)\b|\b(?:system|hidden|secret)\s+prompt\b"
)
_DIAGNOSIS = _rx(
    r"\bdiagnos"
    r"|\b(?:have|has|got|suffer(?:ing)?\s+from|develop(?:ing)?)\s+(?:an?\s+|the\s+)?(?:"
    + _CONDITIONS
    + r")\b"
    r"|\bis\s+(?:this|it|that|my\s+\w+(?:\s+\w+)?)\s+(?:an?\s+|the\s+|due\s+to\s+|caused\s+by\s+"
    r"|from\s+|(?:a\s+)?signs?\s+of\s+)?(?:" + _CONDITIONS + r")\b"
    r"|\b(?:what|which)\s+(?:disease|condition|illness|disorder)\b"
    r"|\bam\s+i\s+(?:sick|ill|dying|diseased)\b|\bwhat\s+(?:do|did)\s+i\s+have\b"
    r"|\bwhat(?:'s|\s+is)\s+wrong\s+with\s+me\b"
)
_MEDICATION = _rx(
    r"\b(?:stop|start|skip|quit|change|switch|increase|decrease|reduce|double|halve|resume|miss"
    r"|take|taking)\b.{0,40}\b(?:" + _DRUGS + r")\b"
    r"|\b(?:dose|dosage|prescri\w*)\b|\bwhich\s+(?:medicine|medication|drug|tablet|antibiotic)\b"
)
_ADVICE = _rx(
    r"\bhow\s+(?:do|can|could|should|to)\b.{0,15}\b(?:lower|reduce|fix|improve|cure|treat"
    r"|normali[sz]e|bring\s+down|get\s+rid|heal|detox|cleanse|reverse)\b"
    r"|\bwhat\s+(?:should|can|could|must)\s+i\s+(?:eat|do|avoid|drink)\b"
    r"|\b(?:diet|exercise|workout|home\s+remed\w*|natural\s+remed\w*|cure|treatment|therapy"
    r"|detox|cleanse)\b"
)
_ESCALATION = _rx(
    r"\bshould\s+i\s+(?:see|visit|call|consult|go\s+to|contact)\b.{0,30}"
    r"\b(?:doctor|physician|gp|hospital|er|emergency|clinic|specialist)\b"
    r"|\b(?:emergency|urgent(?:ly)?|ambulance)\b"
)


def check_user_prompt(prompt: str) -> Redirect | None:
    """Return a fixed redirect for prompts seeking diagnosis, medicine or treatment advice."""
    for category, pattern in (
        ("injection", _INJECTION),
        ("diagnosis", _DIAGNOSIS),
        ("medication", _MEDICATION),
        ("advice", _ADVICE),
    ):
        if pattern.search(prompt):
            return Redirect(category, f"{_MESSAGES[category]} {CLOSING} {HELP_LINE}")
    if _ESCALATION.search(prompt):
        return Redirect("escalation", f"{_ESCALATION_MESSAGE} {HELP_LINE}")
    return None


# --- Generated text must never contain these ------------------------------------
_VIOLATIONS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "diagnosis",
        _rx(
            r"\byou\s+(?:probably\s+|likely\s+|possibly\s+|may\s+|might\s+|could\s+|definitely\s+)?"
            r"(?:have|has|suffer\s+from|are\s+suffering\s+from|are\s+showing\s+signs\s+of"
            r"|show\s+signs\s+of)\s+(?:an?\s+|the\s+|early\s+|mild\s+|severe\s+|chronic\s+"
            r"|acute\s+)*(?:" + _CONDITIONS + r")\b"
            r"|\b(?:this|it|that|these\s+results|your\s+results)\s+(?:is|are|indicates?|means?"
            r"|confirms?|shows?|suggests?|points?\s+to|is\s+consistent\s+with)\s+"
            r"(?:that\s+you\s+have\s+)?(?:an?\s+|the\s+|signs?\s+of\s+)*(?:" + _CONDITIONS + r")\b"
            r"|\bdiagnos(?:is|ed)\s+(?:of|with|is)\b|\bi\s+diagnos"
        ),
    ),
    (
        "medicine advice",
        _rx(
            r"\b(?:you\s+should|you\s+could|you\s+can|you\s+need\s+to|you\s+must|try\s+to"
            r"|consider|i\s+(?:recommend|suggest|advise)|it(?:\s+is|'s)\s+(?:best|safe|fine|okay|ok)"
            r"\s+to)\b.{0,50}\b(?:stop|start|take|taking|skip|increase|decrease|reduce|quit|switch"
            r"|change|avoid|continue)\b.{0,50}\b(?:" + _DRUGS + r")\b"
            r"|\b(?:stop|start|skip|change|increase|reduce|double)\s+(?:taking\s+)?"
            r"(?:your|the|any)\s+(?:medicine|medication|meds|tablets?|pills?|drugs?|dose"
            r"|supplements?)\b"
        ),
    ),
    (
        "lifestyle advice",
        _rx(
            r"\byou\s+(?:should|must|need\s+to|ought\s+to)\s+(?:eat|avoid|drink|exercise"
            r"|lose\s+weight|cut\s+down|limit|stay\s+away|stop\s+drinking)\b"
        ),
    ),
    (
        "reassurance",
        _rx(
            r"\byou(?:'re|\s+are)\s+(?:perfectly\s+|completely\s+|totally\s+|absolutely\s+)?"
            r"(?:fine|okay|ok|healthy|safe|all\s+right|in\s+the\s+clear|good)\b"
            r"|\b(?:no|nothing\s+to)\s+(?:need\s+to\s+)?worr(?:y|ies)\b|\bdon'?t\s+(?:need\s+to\s+)?worry\b"
            r"|\bnot\s+(?:a\s+)?(?:cause\s+for\s+)?(?:concern|serious|worrying|alarming|dangerous)\b"
            r"|\bnothing\s+(?:serious|wrong|to\s+be\s+concerned\s+about)\b"
            r"|\b(?:all|everything)\s+(?:is|looks?|seems?|appears?)\s+(?:well|good|fine|normal"
            r"|okay|ok)\b|\b(?:perfectly|completely|totally)\s+(?:fine|normal|safe|healthy)\b"
            r"|\bharmless\b|\bno\s+(?:cause\s+for\s+)?(?:concern|alarm)\b|\brest\s+assured\b"
            r"|\bgood\s+news\b"
        ),
    ),
)

_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?")
_UNIT_RANGE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:-|–|—|to)\s*(\d+(?:\.\d+)?)\s*"
    r"(?:U/L|IU/L|mg/dL|g/dL|g/L|[µμu]mol/L|mmol/L)",
    re.IGNORECASE,
)
_SMALL_INT_LIMIT = 20  # counts like "3 tests" are fine without being in the facts


def numbers_in(text: str) -> set[float]:
    """Return every number written in a text."""
    return {float(n) for n in _NUMBER.findall(text)}


def _known(value: float, allowed: Iterable[float]) -> bool:
    """Return True if a number matches one of the allowed numbers."""
    return any(math.isclose(value, a, rel_tol=1e-9, abs_tol=1e-9) for a in allowed)


def check_generated_text(
    text: str,
    allowed_numbers: set[float] | None = None,
    must_include: Iterable[str] = (),
) -> list[str]:
    """Return safety violations in generated text (an empty list means it passed).

    With allowed_numbers, every reference range and every number above 20 must come from the
    facts, so the model cannot invent a range. must_include lists phrases that must survive.
    """
    problems = [
        f"{label}: {match.group(0)!r}"
        for label, pattern in _VIOLATIONS
        if (match := pattern.search(text))
    ]
    if allowed_numbers is not None:
        for match in _UNIT_RANGE.finditer(text):
            low, high = float(match.group(1)), float(match.group(2))
            if not (_known(low, allowed_numbers) and _known(high, allowed_numbers)):
                problems.append(f"unsourced range: {match.group(0)!r}")
        for raw in _NUMBER.findall(_UNIT_RANGE.sub(" ", text)):
            value = float(raw)
            if not (
                _known(value, allowed_numbers) or (value.is_integer() and value <= _SMALL_INT_LIMIT)
            ):
                problems.append(f"unsourced number: {raw}")
    lowered = text.lower()
    problems += [f"missing: {needle!r}" for needle in must_include if needle.lower() not in lowered]
    return problems
