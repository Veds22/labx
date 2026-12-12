"""Deterministic triage rules: compare a value to the report's own reference range."""

from __future__ import annotations

from labx.models import Tier


def classify_value(
    test_id: str,
    value: float,
    ref_low: float | None,
    ref_high: float | None,
) -> Tier:
    """Return the triage tier using the report's range (UNKNOWN_RANGE if absent)."""
    raise NotImplementedError


def is_plausible(test_id: str, value: float) -> bool:
    """Return False if a value is outside generic sanity bounds (warning only)."""
    raise NotImplementedError
