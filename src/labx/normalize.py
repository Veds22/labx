"""Map raw test names and units from reports onto canonical KB test ids and units."""

from __future__ import annotations

import re
from functools import lru_cache

from labx.classify import is_plausible
from labx.config import TEST_IDS
from labx.kb.loader import build_alias_index, load_entries, normalize_key
from labx.models import ExtractedReport, ExtractedResult


@lru_cache(maxsize=1)
def _kb() -> tuple[dict[str, str], dict[str, list[str]]]:
    """Return the alias index and the unit variants per test, loaded once."""
    entries = load_entries()
    units = {t: [str(u) for u in (e.get("unit_variants") or [])] for t, e in entries.items()}
    return build_alias_index(entries), units


def _unit_key(unit: str) -> str:
    """Lowercase a unit and unify micro signs so 'µmol/L' and 'umol/l' match."""
    return re.sub(r"\s+", "", unit.lower().replace("µ", "u").replace("μ", "u"))


def normalize_test_name(raw_name: str) -> str | None:
    """Return the canonical test id for a raw name or alias, or None if unrecognised."""
    index, _ = _kb()
    candidates = [raw_name, re.sub(r"\(.*?\)", " ", raw_name), *re.findall(r"\((.*?)\)", raw_name)]
    for candidate in candidates:
        test_id = index.get(normalize_key(candidate))
        if test_id in TEST_IDS:
            return test_id
    return None


def normalize_unit(test_id: str, raw_unit: str | None) -> str | None:
    """Return a canonical unit string for a test, or None if the unit is unknown."""
    if not raw_unit or not raw_unit.strip():
        return None
    _, units = _kb()
    wanted = _unit_key(raw_unit)
    return next((u for u in units.get(test_id, []) if _unit_key(u) == wanted), None)


def is_canonical_unit(test_id: str, unit: str | None) -> bool:
    """Return True if the unit is the KB's first (reference) unit for the test."""
    _, units = _kb()
    variants = units.get(test_id, [])
    return bool(variants) and unit == variants[0]


def row_issues(result: ExtractedResult) -> list[str]:
    """List reasons a human should double-check one extracted row."""
    issues: list[str] = []
    if result.test_id is None:
        issues.append("test name not recognised")
    if result.value is None:
        issues.append("no value")
    if result.test_id and result.unit is None:
        issues.append("unit missing or unknown")
    if result.ref_low is None and result.ref_high is None:
        issues.append("no reference range")
    if None not in (result.ref_low, result.ref_high) and result.ref_low > result.ref_high:
        issues.append("range is inverted")
    if (
        result.test_id
        and result.value is not None
        and is_canonical_unit(result.test_id, result.unit)
        and not is_plausible(result.test_id, result.value)
    ):
        issues.append("value looks implausible")
    return issues


def normalize_report(report: ExtractedReport) -> ExtractedReport:
    """Fill test ids and units, and flag rows that need a human look."""
    seen: set[str] = set()
    rows: list[ExtractedResult] = []
    for row in report.results:
        test_id = normalize_test_name(row.raw_name)
        unit = normalize_unit(test_id, row.unit) if test_id else None
        updated = row.model_copy(update={"test_id": test_id, "unit": unit})
        issues = row_issues(updated)
        if test_id in seen:
            issues.append("duplicate test in this report")
        if test_id:
            seen.add(test_id)
        rows.append(updated.model_copy(update={"low_confidence": bool(issues)}))
    return report.model_copy(update={"results": rows})
