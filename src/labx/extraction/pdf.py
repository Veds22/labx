"""Extract raw text from text-based PDF reports with pdfplumber."""

from __future__ import annotations

from pathlib import Path

import pdfplumber


def extract_text(pdf_path: Path) -> str:
    """Return the text of all pages, or an empty string for scanned PDFs."""
    with pdfplumber.open(pdf_path) as pdf:
        pages = [page.extract_text() or "" for page in pdf.pages]
    return "\n".join(pages).strip()
