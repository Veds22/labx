"""Smoke tests: the package imports and config is internally consistent."""

from labx import config, models


def test_all_tests_have_plausible_bounds() -> None:
    """Every in-scope test id has a plausibility bound and an escalation multiple."""
    assert set(config.TEST_IDS) == set(config.PLAUSIBLE_BOUNDS)
    assert set(config.TEST_IDS) == set(config.SEE_DOCTOR_MULTIPLE)


def test_low_side_tests_are_in_scope() -> None:
    """Low-side tests are a subset of the in-scope tests."""
    assert config.LOW_SIDE_TESTS <= set(config.TEST_IDS)


def test_tier_values() -> None:
    """Tier values match the strings documented in PROJECT_CONTEXT.md."""
    assert models.Tier.NORMAL.value == "normal"
    assert models.Tier.SEE_DOCTOR_PROMPTLY.value == "see_doctor_promptly"
