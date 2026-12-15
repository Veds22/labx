"""Tests for the KB loader and validator."""

from datetime import date

from labx.kb.loader import load_entries, lookup_test
from labx.kb.validate import validate_entries, validate_entry


def _entry():
    """Return a minimal valid KB entry."""
    return {
        "id": "alt", "canonical_name": "ALT", "aliases": ["ALT"], "category": "liver",
        "unit_variants": ["U/L"], "what_it_measures": "An enzyme.", "if_high_common_reasons": [],
        "if_low": "", "urgent_flags": "", "questions_for_doctor": [],
        "sources": [{"title": "t", "url": "https://x.org", "accessed": date(2026, 1, 1)}],
        "reviewed_by": None, "last_verified": date(2026, 1, 1),
    }  # fmt: skip


def test_real_kb_is_valid():
    """All shipped entries pass the validator."""
    assert validate_entries() == []


def test_valid_entry_passes_and_missing_source_fails():
    """A source URL is mandatory."""
    assert validate_entry(_entry(), "alt") == []
    assert validate_entry({**_entry(), "sources": []}, "alt")


def test_reference_ranges_are_rejected():
    """Entries may not embed numeric ranges."""
    bad = {**_entry(), "what_it_measures": "Normal is 7-56 U/L."}
    assert any("range" in p for p in validate_entry(bad, "alt"))


def test_lookup_by_alias():
    """Aliases and ids find the same entry."""
    entries = load_entries()
    assert lookup_test("SGPT", entries)["id"] == "alt"
    assert lookup_test("nonsense", entries) is None
