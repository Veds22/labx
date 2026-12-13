"""Tests for chart data preparation and figure structure."""

from datetime import date

from charts import TIER_COLORS, latest_unit_points, summary_figure, trend_figure
from labx.config import TEST_IDS
from labx.models import Tier


def point(day, value, low=0.0, high=40.0, unit="U/L", tier=Tier.NORMAL):
    """Build a history point like db.get_history returns."""
    return {
        "report_id": day, "report_date": date(2026, 1, day), "lab_name": "Lab", "value": value,
        "unit": unit, "ref_low": low, "ref_high": high, "tier": tier,
    }  # fmt: skip


def test_tier_colors_cover_every_tier() -> None:
    """Every tier has a colour."""
    assert set(TIER_COLORS) == {t.value for t in Tier}


def test_points_in_other_units_are_dropped() -> None:
    """Only points in the latest result's unit are plotted."""
    history = [point(1, 30, unit="g/L"), point(2, 3.4, unit="g/dL"), point(3, 3.6, unit="g/dL")]
    points, dropped = latest_unit_points(history)
    assert [p["value"] for p in points] == [3.4, 3.6]
    assert dropped == 1
    assert latest_unit_points([]) == ([], 0)


def test_single_point_draws_range_bar_and_marker() -> None:
    """One result shows its range as a short bar plus the value marker."""
    fig = trend_figure([point(1, 50)], "ALT")
    assert len(fig.data) == 2
    assert list(fig.data[0].y) == [0.0, 40.0]


def test_band_uses_each_reports_own_range() -> None:
    """The band steps through each report's stored range."""
    fig = trend_figure([point(1, 50, high=40), point(2, 45, high=35)], "ALT")
    assert list(fig.data[0].y) == [40, 35]
    assert fig.data[0].line.shape == "hv"


def test_unknown_range_leaves_a_gap_not_a_band() -> None:
    """A point with no printed range gets no band."""
    fig = trend_figure([point(1, 50, low=None, high=None), point(2, 45)], "ALT")
    assert fig.data[0].y[0] is None
    assert fig.data[1].y[0] is None


def test_one_sided_ranges_get_sensible_edges() -> None:
    """High-only ranges start at zero; low-only ranges extend above the data."""
    high_only = trend_figure([point(1, 50, low=None, high=40), point(2, 45, low=None, high=40)], "x")
    assert list(high_only.data[1].y) == [0.0, 0.0]
    low_only = trend_figure([point(1, 3.0, low=3.5, high=None), point(2, 3.2, low=3.5, high=None)], "x")
    assert all(edge > 3.5 for edge in low_only.data[0].y)


def test_summary_has_a_panel_per_test_even_without_data() -> None:
    """The overview always shows all 8 titles and marks empty panels."""
    names = {t: t for t in TEST_IDS}
    fig = summary_figure({"alt": [point(1, 50), point(2, 45)]}, names)
    titles = [a.text for a in fig.layout.annotations]
    assert len(titles) == 8
    assert titles.count("alt") == 1
    assert sum("(no data)" in t for t in titles) == 7
