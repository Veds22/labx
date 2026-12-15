"""Boundary tests for deterministic triage against the report's own range."""

import pytest

from labx.classify import classify_value, is_plausible


@pytest.mark.parametrize(
    ("test_id", "value", "low", "high", "tier"),
    [
        ("alt", 40, 0, 40, "normal"),
        ("alt", 41, 0, 40, "mild"),
        ("alt", 80, 0, 40, "mild"),
        ("alt", 81, 0, 40, "marked"),
        ("alt", 200, 0, 40, "marked"),
        ("alt", 201, 0, 40, "see_doctor_promptly"),
        ("alt", 62, 7, 35, "mild"),
        ("albumin", 3.5, 3.5, 5.0, "normal"),
        ("albumin", 3.3, 3.5, 5.0, "mild"),
        ("albumin", 1.5, 3.5, 5.0, "marked"),
        ("albumin", 1.0, 3.5, 5.0, "see_doctor_promptly"),
        ("total_protein", 5.0, 6.0, 8.3, "mild"),
        ("bilirubin_direct", 0.2, 0.0, 0.3, "normal"),
        ("alt", 50, None, None, "unknown_range"),
        ("alt", 50, 0, None, "unknown_range"),
        ("alp", 30, 50, 20, "unknown_range"),
    ],
)
def test_tiers(test_id, value, low, high, tier):
    """Each boundary lands in the expected tier."""
    assert classify_value(test_id, value, low, high).value == tier


def test_invalid_inputs_raise():
    """Unknown tests and negative or non-finite values are rejected."""
    with pytest.raises(ValueError):
        classify_value("nope", 1, 0, 2)
    with pytest.raises(ValueError):
        classify_value("alt", -1, 0, 40)
    with pytest.raises(ValueError):
        classify_value("alt", float("nan"), 0, 40)


def test_plausibility():
    """Generic bounds only warn about absurd values."""
    assert is_plausible("alt", 80) and not is_plausible("alt", 99999)
