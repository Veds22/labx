"""Tests for alias and unit normalization and review flags."""

from labx.models import ExtractedResult
from labx.normalize import normalize_test_name, normalize_unit, row_issues


def test_aliases_map_to_ids():
    """Lab-specific names resolve to canonical test ids."""
    assert normalize_test_name("S.G.P.T.") == "alt"
    assert normalize_test_name("ALT (SGPT)") == "alt"
    assert normalize_test_name("Gamma GT") == "ggt"
    assert normalize_test_name("T. Bilirubin") == "bilirubin_total"
    assert normalize_test_name("Cholesterol") is None


def test_units():
    """Known unit variants normalize; unknown or blank units give None."""
    assert normalize_unit("alt", "iu/l") == "IU/L"
    assert normalize_unit("albumin", "g/L") == "g/L"
    assert normalize_unit("alt", "furlongs") is None
    assert normalize_unit("alt", None) is None


def test_row_issues():
    """Unrecognised, valueless, rangeless rows are flagged for review."""
    issues = row_issues(ExtractedResult(raw_name="x"))
    assert {"test name not recognised", "no value", "no reference range"} <= set(issues)
    ok = ExtractedResult(
        raw_name="ALT", test_id="alt", value=40, unit="U/L", ref_low=0, ref_high=40
    )
    assert row_issues(ok) == []
