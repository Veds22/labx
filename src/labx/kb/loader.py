"""Load KB YAML entries from disk and look them up by id or alias."""

from __future__ import annotations

import re
from pathlib import Path

import yaml

from labx.config import KB_ENTRIES_DIR


def normalize_key(text: str) -> str:
    """Lowercase and drop non-alphanumerics so 'S.G.P.T.' and 'sgpt' match."""
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def load_entries(directory: Path = KB_ENTRIES_DIR) -> dict[str, dict]:
    """Load every *.yaml entry in a directory, keyed by test id."""
    entries: dict[str, dict] = {}
    for path in sorted(directory.glob("*.yaml")):
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            raise ValueError(f"{path.name}: invalid YAML ({exc})") from exc
        if not isinstance(data, dict) or "id" not in data:
            raise ValueError(f"{path.name}: entry must be a mapping with an 'id'")
        entries[str(data["id"])] = data
    return entries


def build_alias_index(entries: dict[str, dict]) -> dict[str, str]:
    """Map normalized ids, canonical names and aliases to test ids."""
    index: dict[str, str] = {}
    for test_id, entry in entries.items():
        names = [test_id, entry.get("canonical_name") or "", *(entry.get("aliases") or [])]
        for name in names:
            key = normalize_key(str(name))
            if key:
                index.setdefault(key, test_id)
    return index


def lookup_test(name_or_alias: str, entries: dict[str, dict] | None = None) -> dict | None:
    """Return the KB entry matching a test id, name or alias, or None."""
    entries = load_entries() if entries is None else entries
    test_id = build_alias_index(entries).get(normalize_key(name_or_alias))
    return entries.get(test_id) if test_id else None
