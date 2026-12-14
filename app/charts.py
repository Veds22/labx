"""Plotly charts: per-test trend with each report's range as a band, plus an 8-test overview."""

from __future__ import annotations

import sqlite3

import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from labx import db
from labx.config import TEST_IDS
from labx.kb.loader import load_entries
from labx.models import Tier

TIER_COLORS = {
    Tier.NORMAL.value: "#2a9d8f",
    Tier.MILD.value: "#e9c46a",
    Tier.MARKED.value: "#f4a261",
    Tier.SEE_DOCTOR_PROMPTLY.value: "#d62828",
    Tier.UNKNOWN_RANGE.value: "#8d99ae",
}
NEUTRAL = "#8d99ae"
BAND_COLOR = "rgba(42, 157, 143, 0.18)"


@st.cache_data
def test_names() -> dict[str, str]:
    """Map each in-scope test id to its canonical name."""
    entries = load_entries()
    return {t: entries.get(t, {}).get("canonical_name", t) for t in TEST_IDS}


def latest_unit_points(history: list[dict]) -> tuple[list[dict], int]:
    """Keep only points in the latest result's unit; return them and how many were dropped."""
    if not history:
        return [], 0
    unit = history[-1]["unit"]
    kept = [p for p in history if p["unit"] == unit]
    return kept, len(history) - len(kept)


def _range_text(point: dict) -> str:
    """Describe a point's stored reference range for hover text."""
    low, high = point["ref_low"], point["ref_high"]
    if low is None and high is None:
        return "not given"
    return f"{'?' if low is None else f'{low:g}'} - {'?' if high is None else f'{high:g}'}"


def _hover(point: dict) -> str:
    """Build hover text for a trend point."""
    return (
        f"{point['report_date']}<br>{point['value']:g} {point['unit'] or ''}"
        f"<br>Tier: {point['tier'].value}<br>Range on report: {_range_text(point)}"
        f"<br>Lab: {point['lab_name'] or 'not set'}"
    )


def _band(points: list[dict]) -> tuple[list[float | None], list[float | None]]:
    """Return lower and upper band edges per point (None where no range was printed)."""
    top = max(max(p["value"], p["ref_high"] or 0.0, p["ref_low"] or 0.0) for p in points) * 1.15
    top = top or 1.0
    lows: list[float | None] = []
    highs: list[float | None] = []
    for p in points:
        low, high = p["ref_low"], p["ref_high"]
        if low is None and high is None:
            lows.append(None)
            highs.append(None)
        else:
            lows.append(0.0 if low is None else low)
            highs.append(top if high is None else high)
    return lows, highs


def trend_figure(points: list[dict], name: str) -> go.Figure:
    """Line chart of one test over time with each report's range shaded behind it."""
    dates = [p["report_date"] for p in points]
    lows, highs = _band(points)
    fig = go.Figure()
    if len(points) == 1:
        if lows[0] is not None:
            fig.add_trace(
                go.Scatter(
                    x=[dates[0], dates[0]], y=[lows[0], highs[0]], mode="lines",
                    line={"width": 10, "color": BAND_COLOR}, name="Range on report",
                    hoverinfo="skip",
                )
            )  # fmt: skip
    else:
        fig.add_trace(
            go.Scatter(
                x=dates, y=highs, mode="lines", line={"width": 0, "shape": "hv"},
                showlegend=False, hoverinfo="skip",
            )
        )  # fmt: skip
        fig.add_trace(
            go.Scatter(
                x=dates, y=lows, mode="lines", line={"width": 0, "shape": "hv"},
                fill="tonexty", fillcolor=BAND_COLOR, name="Range on report", hoverinfo="skip",
            )
        )  # fmt: skip
    fig.add_trace(
        go.Scatter(
            x=dates, y=[p["value"] for p in points], mode="lines+markers",
            line={"color": NEUTRAL, "width": 2},
            marker={
                "size": 11,
                "color": [TIER_COLORS.get(p["tier"], NEUTRAL) for p in points],
                "line": {"width": 1, "color": "#333333"},
            },
            text=[_hover(p) for p in points], hoverinfo="text", name=name,
        )
    )  # fmt: skip
    fig.update_layout(
        title=name,
        yaxis={"title": points[-1]["unit"] or "", "rangemode": "tozero"},
        xaxis={"title": "Report date"},
        legend={"orientation": "h"},
        margin={"l": 10, "r": 10, "t": 50, "b": 10},
    )
    return fig


def summary_figure(histories: dict[str, list[dict]], names: dict[str, str]) -> go.Figure:
    """Small multiples of all tests; the latest result's tier is a larger labelled marker."""
    titles = [names[t] if histories.get(t) else f"{names[t]} (no data)" for t in TEST_IDS]
    fig = make_subplots(rows=2, cols=4, subplot_titles=titles, vertical_spacing=0.2)
    for i, test_id in enumerate(TEST_IDS):
        points, _ = latest_unit_points(histories.get(test_id, []))
        if not points:
            continue
        n = len(points)
        fig.add_trace(
            go.Scatter(
                x=[p["report_date"] for p in points], y=[p["value"] for p in points],
                mode="lines+markers+text", line={"color": NEUTRAL, "width": 1},
                marker={
                    "color": [TIER_COLORS.get(p["tier"], NEUTRAL) for p in points],
                    "size": [6] * (n - 1) + [13],
                },
                text=[""] * (n - 1) + [points[-1]["tier"].value], textposition="top center",
                textfont={"size": 9}, hovertext=[_hover(p) for p in points], hoverinfo="text",
                showlegend=False,
            ),
            row=i // 4 + 1, col=i % 4 + 1,
        )  # fmt: skip
    for tier, color in TIER_COLORS.items():
        fig.add_trace(
            go.Scatter(
                x=[None], y=[None], mode="markers", marker={"color": color, "size": 10}, name=tier
            ),
            row=1, col=1,
        )  # fmt: skip
    fig.update_layout(
        height=460, legend={"orientation": "h"}, margin={"l": 10, "r": 10, "t": 40, "b": 10}
    )
    return fig


def show_trend(history: list[dict], name: str) -> None:
    """Render one test's trend with the single-point and mixed-unit notices."""
    points, dropped = latest_unit_points(history)
    if not points:
        st.info("No results for this test yet.")
        return
    if len(points) == 1:
        st.info("Add more reports to see a trend. Showing the single result and its range.")
    if dropped:
        st.caption(f"{dropped} earlier result(s) use a different unit and are not plotted.")
    st.plotly_chart(trend_figure(points, name))
    st.caption("Shaded band: the reference range printed on each report. Informational only.")


def trends_tab(conn: sqlite3.Connection, member_id: int) -> None:
    """Render the overview and the per-test trend for the selected person."""
    names = test_names()
    histories = {t: db.get_history(conn, member_id, t) for t in TEST_IDS}
    if not any(histories.values()):
        st.info("Save a report to see trends.")
        return
    st.subheader("All tests at a glance")
    st.plotly_chart(summary_figure(histories, names))
    st.subheader("Trend for one test")
    options = [t for t in TEST_IDS if histories[t]]
    test_id = st.selectbox("Test", options, format_func=names.get)
    show_trend(histories[test_id], names[test_id])
