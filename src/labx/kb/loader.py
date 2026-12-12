"""Load KB YAML entries from disk and look them up by id or alias."""

from __future__ import annotations


def load_entries() -> dict[str, dict]:
    """Load every YAML entry in kb/entries keyed by test id."""
    raise NotImplementedError


def lookup_test(name_or_alias: str) -> dict | None:
    """Return the KB entry matching a test id or alias, or None."""
    raise NotImplementedError
