"""Boundary tests for deterministic triage rules."""

import math

import pytest

from labx import config
from labx.classify import classify_value, is_plausible
from labx.models import Tier

N, M, K, S, U = (
    Tier.NORMAL,
    Tier.MILD,
    Tier.MARKED,
    Tier.SEE_DOCTOR_PROMPTLY,
    Tier.UNKNOWN_RANGE,
)


@pytest.mark.parametrize(
    ("test_id", "value", "low", "high", "expected"),
    [
        # ALT, range 0-40 (a zero lower limit means "no lower limit")
        ("alt", 0, 0, 40, N),
        ("alt", 40, 0, 40, N),
        ("alt", 40.01, 0, 40, M),
        ("alt", 80, 0, 40, M),
        ("alt", 80.01, 0, 40, K),
        ("alt", 200, 0, 40, K),
        ("alt", 200.01, 0, 40, S),
        # ALT with a lower limit: below range is capped at mild
        ("alt", 7, 7, 40, N),
        ("alt", 6.99, 7, 40, M),
        ("alt", 0, 7, 40, M),
        # ALP, range 44-147
        ("alp", 147, 44, 147, N),
        ("alp", 294, 44, 147, M),
        ("alp", 294.01, 44, 147, K),
        ("alp", 735, 44, 147, K),
        ("alp", 735.01, 44, 147, S),
        # Direct bilirubin, range 0-0.3 (float noise must not flip boundaries)
        ("bilirubin_direct", 0.3, 0, 0.3, N),
        ("bilirubin_direct", 0.6, 0, 0.3, M),
        ("bilirubin_direct", 0.61, 0, 0.3, K),
        ("bilirubin_direct", 1.5, 0, 0.3, K),
        ("bilirubin_direct", 1.51, 0, 0.3, S),
        # Albumin, range 3.5-5.0: low side graded, high side capped at mild
        ("albumin", 3.5, 3.5, 5.0, N),
        ("albumin", 5.0, 3.5, 5.0, N),
        ("albumin", 3.49, 3.5, 5.0, M),
        ("albumin", 1.75, 3.5, 5.0, M),
        ("albumin", 1.74, 3.5, 5.0, K),
        ("albumin", 1.17, 3.5, 5.0, K),
        ("albumin", 1.16, 3.5, 5.0, S),
        ("albumin", 0, 3.5, 5.0, S),
        ("albumin", 5.01, 3.5, 5.0, M),
        # Total protein, range 6.0-8.3
        ("total_protein", 5.9, 6.0, 8.3, M),
        ("total_protein", 3.0, 6.0, 8.3, M),
        ("total_protein", 2.99, 6.0, 8.3, K),
        ("total_protein", 2.0, 6.0, 8.3, K),
        ("total_protein", 1.99, 6.0, 8.3, S),
        # Unusable ranges are never guessed
        ("alt", 50, None, None, U),
        ("alt", 50, 7, None, U),
        ("alt", 50, 0, 0, U),
        ("alt", 50, 40, 7, U),
        ("albumin", 3.0, None, 5.0, U),
    ],
)
def test_classify_boundaries(test_id, value, low, high, expected) -> None:
    """Each boundary lands in the documented tier."""
    assert classify_value(test_id, value, low, high) == expected


@pytest.mark.parametrize(
    ("test_id", "value"),
    [("alt", -1), ("alt", math.nan), ("alt", math.inf), ("not_a_test", 10)],
)
def test_classify_rejects_invalid_input(test_id, value) -> None:
    """Invalid ids and values raise instead of returning a tier."""
    with pytest.raises(ValueError):
        classify_value(test_id, value, 0, 40)


def test_plausibility_bounds() -> None:
    """Sanity bounds flag absurd values and accept ordinary ones."""
    assert is_plausible("alt", 45)
    assert not is_plausible("alt", 50_000)
    assert not is_plausible("albumin", math.nan)
    with pytest.raises(ValueError):
        is_plausible("not_a_test", 1)


def test_config_bands_are_ordered() -> None:
    """Escalation thresholds must be stricter than the mild band, or 'marked' is empty."""
    assert all(m > config.MILD_MULTIPLE for m in config.SEE_DOCTOR_MULTIPLE.values())
    assert all(d > config.MILD_MULTIPLE for d in config.SEE_DOCTOR_LOW_DIVISOR.values())
    assert set(config.SEE_DOCTOR_LOW_DIVISOR) == set(config.LOW_SIDE_TESTS)
