"""KB validator: fail on missing fields or sources, or on embedded reference ranges."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import yaml

from labx.config import KB_ENTRIES_DIR, TEST_IDS
from labx.kb.loader import normalize_key

_REQUIRED_KEYS = (
    "id",
    "canonical_name",
    "aliases",
    "category",
    "unit_variants",
    "what_it_measures",
    "if_high_common_reasons",
    "if_low",
    "urgent_flags",
    "questions_for_doctor",
    "sources",
    "reviewed_by",
    "last_verified",
)
_UNITS = r"(?:u/l|iu/l|g/dl|g/l|mg/dl|µmol/l|umol/l|mmol/l)"
_NUM = r"\d+(?:\.\d+)?"
_RANGE_RE = re.compile(rf"{_NUM}\s*(?:-|–|—|to)\s*{_NUM}\s*{_UNITS}", re.IGNORECASE)
_THRESHOLD_RE = re.compile(
    rf"(?:>|<|≥|≤|above|below|over|under)\s*{_NUM}\s*{_UNITS}", re.IGNORECASE
)


def _is_text(value: object) -> bool:
    """Return True for a non-empty string."""
    return isinstance(value, str) and bool(value.strip())


def _text_fields(entry: dict) -> list[str]:
    """Collect every free-text string in an entry for range scanning."""
    parts: list[str] = []
    for key in ("what_it_measures", "if_low", "urgent_flags"):
        if isinstance(entry.get(key), str):
            parts.append(entry[key])
    for key in ("if_high_common_reasons", "questions_for_doctor"):
        value = entry.get(key)
        if isinstance(value, list):
            parts.extend(item for item in value if isinstance(item, str))
    return parts


def _check_lists(entry: dict) -> list[str]:
    """Check list-typed fields hold lists of strings and aliases/units are non-empty."""
    problems: list[str] = []
    for key in ("aliases", "unit_variants"):
        value = entry.get(key)
        if not isinstance(value, list) or not value or not all(_is_text(v) for v in value):
            problems.append(f"'{key}' must be a non-empty list of strings")
    for key in ("if_high_common_reasons", "questions_for_doctor"):
        value = entry.get(key)
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            problems.append(f"'{key}' must be a list of strings")
    for key in ("if_low", "urgent_flags"):
        if not isinstance(entry.get(key), str):
            problems.append(f"'{key}' must be a string (empty if the source does not say)")
    return problems


def _check_sources(entry: dict) -> list[str]:
    """Check there is at least one well-formed source with a URL and access date."""
    sources = entry.get("sources")
    if not isinstance(sources, list) or not sources:
        return ["'sources' needs at least one source with a URL"]
    problems: list[str] = []
    for i, source in enumerate(sources, start=1):
        if not isinstance(source, dict):
            problems.append(f"sources[{i}] must be a mapping")
            continue
        if not _is_text(source.get("title")):
            problems.append(f"sources[{i}] needs a title")
        url = source.get("url")
        if not (_is_text(url) and url.startswith(("http://", "https://"))):
            problems.append(f"sources[{i}] needs an http(s) url")
        if not isinstance(source.get("accessed"), date):
            problems.append(f"sources[{i}] needs an 'accessed' date (YYYY-MM-DD)")
    return problems


def validate_entry(entry: dict, stem: str) -> list[str]:
    """Return problems for one entry whose file name (without .yaml) is `stem`."""
    missing = [key for key in _REQUIRED_KEYS if key not in entry]
    if missing:
        return [f"missing keys: {', '.join(missing)}"]

    problems: list[str] = []
    if entry["id"] != stem:
        problems.append(f"id {entry['id']!r} must match the file name {stem!r}")
    if not _is_text(entry["canonical_name"]):
        problems.append("'canonical_name' must be non-empty")
    if entry["category"] != "liver":
        problems.append("'category' must be 'liver' for the MVP")
    if not _is_text(entry["what_it_measures"]):
        problems.append("'what_it_measures' must be non-empty")
    problems += _check_lists(entry)
    problems += _check_sources(entry)
    if entry["reviewed_by"] is not None and not _is_text(entry["reviewed_by"]):
        problems.append("'reviewed_by' must be null until a human reviews it")
    if not isinstance(entry["last_verified"], date):
        problems.append("'last_verified' must be a date (YYYY-MM-DD)")
    for text in _text_fields(entry):
        if _RANGE_RE.search(text) or _THRESHOLD_RE.search(text):
            problems.append(f"contains a numeric range or threshold (use the report's): {text!r}")
    return problems


def validate_entries(
    directory: Path = KB_ENTRIES_DIR,
    required_ids: tuple[str, ...] = TEST_IDS,
) -> list[str]:
    """Return all KB problems across a directory (empty list means valid)."""
    problems: list[str] = []
    entries: dict[str, dict] = {}
    for path in sorted(directory.glob("*.yaml")):
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except yaml.YAMLError as exc:
            problems.append(f"{path.name}: invalid YAML ({exc})")
            continue
        if not isinstance(data, dict):
            problems.append(f"{path.name}: entry must be a mapping")
            continue
        problems += [f"{path.name}: {p}" for p in validate_entry(data, path.stem)]
        if "id" in data:
            entries[str(data["id"])] = data

    for test_id in required_ids:
        if test_id not in entries:
            problems.append(f"{test_id}.yaml: missing KB entry")

    owners: dict[str, str] = {}
    for test_id, entry in entries.items():
        aliases = entry.get("aliases") if isinstance(entry.get("aliases"), list) else []
        for alias in aliases:
            key = normalize_key(str(alias))
            if key in owners and owners[key] != test_id:
                problems.append(f"alias {alias!r} is shared by {owners[key]} and {test_id}")
            owners.setdefault(key, test_id)
    return problems


def main() -> int:
    """CLI entry point: print problems and return a non-zero exit code if any."""
    problems = validate_entries()
    if problems:
        print(f"KB validation failed ({len(problems)} problem(s)):")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print("KB validation passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
