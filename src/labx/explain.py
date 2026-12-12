"""KB-grounded plain-language explanations and questions for the doctor."""

from __future__ import annotations

from labx.models import Result


def explain_result(result: Result) -> str:
    """Phrase a KB-sourced explanation of one result without diagnosing or reassuring."""
    raise NotImplementedError


def questions_for_doctor(results: list[Result]) -> list[str]:
    """Collect KB-sourced questions to ask a doctor for the given results."""
    raise NotImplementedError
