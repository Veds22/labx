"""Pydantic schemas shared across extraction, classification, storage and the UI."""

from __future__ import annotations

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, Field


class Tier(StrEnum):
    """Triage tiers assigned by deterministic rules in classify.py."""

    NORMAL = "normal"
    MILD = "mild"
    MARKED = "marked"
    SEE_DOCTOR_PROMPTLY = "see_doctor_promptly"
    UNKNOWN_RANGE = "unknown_range"


class ExtractedResult(BaseModel):
    """One test value as read from a report, before the user confirms it."""

    raw_name: str
    test_id: str | None = None  # filled by normalize.py
    value: float | None = None
    unit: str | None = None
    ref_low: float | None = None
    ref_high: float | None = None
    low_confidence: bool = False


class ExtractedReport(BaseModel):
    """A whole report as extracted, with header fields and its results."""

    report_date: date | None = None
    lab_name: str | None = None
    results: list[ExtractedResult] = Field(default_factory=list)


class FamilyMember(BaseModel):
    """A person whose reports are tracked."""

    id: int | None = None
    name: str
    relation: str | None = None
    sex: str | None = None
    dob: date | None = None


class Result(BaseModel):
    """A confirmed, stored test result with its own reference range and tier."""

    id: int | None = None
    report_id: int | None = None
    test_id: str
    value: float
    unit: str | None = None
    ref_low: float | None = None
    ref_high: float | None = None
    tier: Tier | None = None
    confirmed: bool = False
