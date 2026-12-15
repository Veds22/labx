"""Deterministic triage rules: compare a value to the report's own reference range."""

from __future__ import annotations

import math

from labx import config
from labx.models import Tier

_REL_TOL = 1e-9


def _gt(a: float, b: float) -> bool:
    """Return True if a is greater than b beyond float noise."""
    return a > b and not math.isclose(a, b, rel_tol=_REL_TOL)


def _lt(a: float, b: float) -> bool:
    """Return True if a is less than b beyond float noise."""
    return a < b and not math.isclose(a, b, rel_tol=_REL_TOL)


def _le(a: float, b: float) -> bool:
    """Return True if a is less than or equal to b within float noise."""
    return not _gt(a, b)


def _ge(a: float, b: float) -> bool:
    """Return True if a is greater than or equal to b within float noise."""
    return not _lt(a, b)


def _limit(raw: float | None) -> float | None:
    """Treat a missing or non-positive limit as 'no limit'."""
    return raw if raw is not None and raw > 0 else None


def _grade_above(test_id: str, value: float, ref_high: float) -> Tier:
    """Grade a value above the upper limit using the configured multiples."""
    if _le(value, ref_high * config.MILD_MULTIPLE):
        return Tier.MILD
    if _le(value, ref_high * config.SEE_DOCTOR_MULTIPLE[test_id]):
        return Tier.MARKED
    return Tier.SEE_DOCTOR_PROMPTLY


def _grade_below(test_id: str, value: float, ref_low: float) -> Tier:
    """Grade a value below the lower limit using the configured divisors."""
    if _ge(value, ref_low / config.MILD_MULTIPLE):
        return Tier.MILD
    if _ge(value, ref_low / config.SEE_DOCTOR_LOW_DIVISOR[test_id]):
        return Tier.MARKED
    return Tier.SEE_DOCTOR_PROMPTLY


def classify_value(
    test_id: str,
    value: float,
    ref_low: float | None,
    ref_high: float | None,
) -> Tier:
    """Return the triage tier from the report's own range (UNKNOWN_RANGE if unusable)."""
    if test_id not in config.TEST_IDS:
        raise ValueError(f"unknown test_id: {test_id!r}")
    if not math.isfinite(value) or value < 0:
        raise ValueError(f"invalid value: {value!r}")

    low, high = _limit(ref_low), _limit(ref_high)
    low_primary = test_id in config.LOW_SIDE_TESTS
    if (low if low_primary else high) is None:
        return Tier.UNKNOWN_RANGE
    if low is not None and high is not None and low > high:
        return Tier.UNKNOWN_RANGE

    above = high is not None and _gt(value, high)
    below = low is not None and _lt(value, low)
    if not (above or below):
        return Tier.NORMAL
    if low_primary:
        return _grade_below(test_id, value, low) if below else Tier.MILD
    return _grade_above(test_id, value, high) if above else Tier.MILD


def is_plausible(test_id: str, value: float) -> bool:
    """Return False if a value is outside generic sanity bounds (warning only)."""
    if test_id not in config.PLAUSIBLE_BOUNDS:
        raise ValueError(f"unknown test_id: {test_id!r}")
    lo, hi = config.PLAUSIBLE_BOUNDS[test_id]
    return math.isfinite(value) and lo <= value <= hi
