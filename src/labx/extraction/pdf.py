"""Extract raw text from text-based PDF reports with pdfplumber."""

from __future__ import annotations

from pathlib import Path


def extract_text(pdf_path: Path) -> str:
    """Return the text of all pages, or an empty string for scanned PDFs."""
    raise NotImplementedError
