"""Safety layer: refuse out-of-scope user prompts and vet generated text before display."""

from __future__ import annotations

REFUSAL_MESSAGE = (
    "I can only explain what the values on this report mean in general terms. "
    "Please talk to your doctor about diagnosis, treatment or medicines."
)


def check_user_prompt(prompt: str) -> str | None:
    """Return a refusal message if the prompt seeks diagnosis or medication advice."""
    raise NotImplementedError


def check_generated_text(text: str) -> list[str]:
    """Return safety violations found in generated text (empty list means it passed)."""
    raise NotImplementedError
