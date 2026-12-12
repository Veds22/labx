"""Map raw test names and units from reports onto canonical KB test ids and units."""

from __future__ import annotations


def normalize_test_name(raw_name: str) -> str | None:
    """Return the canonical test id for a raw name or alias, or None if unrecognised."""
    raise NotImplementedError


def normalize_unit(test_id: str, raw_unit: str | None) -> str | None:
    """Return a canonical unit string for a test, or None if the unit is unknown."""
    raise NotImplementedError
