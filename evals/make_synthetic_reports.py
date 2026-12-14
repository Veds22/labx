"""Generate synthetic LFT report PDFs (3 layouts) and ground-truth label JSON files."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from labx import config

Line = tuple[int, int, str, str, int]  # x, y, text, font key, font size

FONTS = {"F1": "Helvetica", "F2": "Helvetica-Bold", "F3": "Courier"}
DATE_FORMATS = {"A": "%d %b %Y", "B": "%Y-%m-%d", "C": "%d/%m/%Y"}
MEMBERS = {"asha": "Asha (demo)", "ravi": "Ravi (demo)"}


def _units(enzyme: str, protein: str) -> dict[str, str]:
    """Build a unit map for one lab layout."""
    return {
        "alt": enzyme, "ast": enzyme, "alp": enzyme, "ggt": enzyme,
        "bilirubin_total": "mg/dL", "bilirubin_direct": "mg/dL",
        "albumin": protein, "total_protein": protein,
    }  # fmt: skip


# Ranges below are invented for synthetic data. They are NOT clinical guidance.
LAYOUTS = {
    "A": {
        "lab": "Sunrise Diagnostics",
        "names": {
            "alt": "ALT (SGPT)", "ast": "AST (SGOT)", "alp": "Alkaline Phosphatase (ALP)",
            "bilirubin_total": "Bilirubin Total", "bilirubin_direct": "Bilirubin Direct",
            "albumin": "Albumin", "total_protein": "Total Protein", "ggt": "GGT",
        },
        "units": _units("U/L", "g/dL"),
        "ranges": {
            "alt": (0, 40), "ast": (0, 40), "alp": (44, 147), "bilirubin_total": (0.3, 1.2),
            "bilirubin_direct": (0.0, 0.3), "albumin": (3.5, 5.0), "total_protein": (6.0, 8.3),
            "ggt": (0, 60),
        },
    },
    "B": {
        "lab": "Metro Path Lab",
        "names": {
            "alt": "ALT", "ast": "AST", "alp": "ALP", "bilirubin_total": "Total Bilirubin",
            "bilirubin_direct": "Direct Bilirubin", "albumin": "Serum Albumin",
            "total_protein": "Serum Total Protein", "ggt": "Gamma GT",
        },
        "units": _units("IU/L", "g/L"),
        "ranges": {
            "alt": (7, 35), "ast": (8, 33), "alp": (40, 130), "bilirubin_total": (0.2, 1.1),
            "bilirubin_direct": (0.0, 0.25), "albumin": (34, 54), "total_protein": (60, 80),
            "ggt": (5, 40),
        },
    },
    "C": {
        "lab": "CityCare Labs",
        "names": {
            "alt": "S.G.P.T.", "ast": "S.G.O.T.", "alp": "ALKP", "bilirubin_total": "T. Bilirubin",
            "bilirubin_direct": "D. Bilirubin", "albumin": "ALB", "total_protein": "TP",
            "ggt": "GGTP",
        },
        "units": _units("U/L", "g/dL"),
        "ranges": {
            "alt": (None, 40), "ast": (None, 40), "alp": (None, 120), "bilirubin_total": (0.1, 1.2),
            "bilirubin_direct": (0.0, 0.3), "albumin": (3.5, 5.2), "total_protein": (6.4, 8.3),
            "ggt": (None, 55),
        },
    },
}  # fmt: skip

# Values are given in each layout's own units.
REPORTS = [
    {"member": "asha", "date": "2026-01-10", "layout": "A", "values": {
        "alt": 78, "ast": 52, "alp": 130, "bilirubin_total": 1.4, "bilirubin_direct": 0.4,
        "albumin": 3.3, "total_protein": 6.6, "ggt": 70}},
    {"member": "asha", "date": "2026-04-12", "layout": "B", "values": {
        "alt": 62, "ast": 44, "alp": 118, "bilirubin_total": 1.2, "bilirubin_direct": 0.3,
        "albumin": 34, "total_protein": 66, "ggt": 52}},
    {"member": "asha", "date": "2026-07-15", "layout": "C", "values": {
        "alt": 41, "ast": 33, "alp": 105, "bilirubin_total": 1.0, "bilirubin_direct": 0.2,
        "albumin": 3.6, "total_protein": 6.9, "ggt": 38}},
    {"member": "asha", "date": "2026-10-20", "layout": "A", "values": {
        "alt": 36, "ast": 30, "alp": 98, "bilirubin_total": 0.9, "bilirubin_direct": 0.2,
        "albumin": 3.8, "total_protein": 7.1, "ggt": 35}},
    {"member": "ravi", "date": "2026-02-02", "layout": "B", "values": {
        "alt": 150, "ast": 120, "alp": 210, "bilirubin_total": 2.4, "bilirubin_direct": 0.9,
        "albumin": 30, "total_protein": 62, "ggt": 140}},
    {"member": "ravi", "date": "2026-05-18", "layout": "C", "values": {
        "alt": 120, "ast": 90, "alp": 180, "bilirubin_total": 2.0,
        "albumin": 3.1, "total_protein": 6.2, "ggt": 110}},
    {"member": "ravi", "date": "2026-08-09", "layout": "A", "values": {
        "alt": 85, "ast": 66, "alp": 160, "bilirubin_total": 1.6, "bilirubin_direct": 0.5,
        "albumin": 3.3, "total_protein": 6.5}},
    {"member": "ravi", "date": "2026-11-23", "layout": "B", "values": {
        "alt": 52, "ast": 41, "alp": 128, "bilirubin_total": 1.2, "bilirubin_direct": 0.3,
        "albumin": 36, "total_protein": 68, "ggt": 60}},
]  # fmt: skip


def _fmt(number: float) -> str:
    """Format a number the way a lab report prints it."""
    return f"{number:g}"


def _range_text(low: float | None, high: float) -> str:
    """Format a reference range, using '< x' for one-sided ranges."""
    return f"< {_fmt(high)}" if low is None else f"{_fmt(low)} - {_fmt(high)}"


def _rows(report: dict) -> list[dict]:
    """Build the per-test rows (also the ground-truth results) for one report."""
    layout = LAYOUTS[report["layout"]]
    rows = []
    for test_id in config.TEST_IDS:
        if test_id not in report["values"]:
            continue
        low, high = layout["ranges"][test_id]
        rows.append(
            {
                "test_id": test_id,
                "raw_name": layout["names"][test_id],
                "value": report["values"][test_id],
                "unit": layout["units"][test_id],
                "ref_low": low,
                "ref_high": high,
            }
        )
    return rows


def _header(report: dict, size_title: int = 16) -> list[Line]:
    """Build the lab name, title, date and patient lines shared by layouts A and C."""
    when = date.fromisoformat(report["date"]).strftime(DATE_FORMATS[report["layout"]])
    return [
        (50, 745, LAYOUTS[report["layout"]]["lab"].upper(), "F2", size_title),
        (50, 725, "Liver Function Test Report (synthetic demo data)", "F1", 10),
        (50, 705, f"Report date: {when}", "F1", 10),
        (50, 691, "Patient: Demo Patient", "F1", 10),
    ]


def _render_a(report: dict, rows: list[dict]) -> list[Line]:
    """Layout A: a four-column table."""
    xs = (50, 280, 350, 420)
    lines = _header(report)
    y = 650
    lines += [
        (x, y, head, "F2", 10)
        for x, head in zip(xs, ("Test", "Result", "Unit", "Reference Range"), strict=True)
    ]
    for row in rows:
        y -= 22
        cells = (
            row["raw_name"],
            _fmt(row["value"]),
            row["unit"],
            _range_text(row["ref_low"], row["ref_high"]),
        )
        lines += [(x, y, text, "F1", 10) for x, text in zip(xs, cells, strict=True)]
    return lines


def _render_b(report: dict, rows: list[dict]) -> list[Line]:
    """Layout B: monospaced text lines with 'Ref:' ranges."""
    when = date.fromisoformat(report["date"]).strftime(DATE_FORMATS["B"])
    texts = [
        LAYOUTS["B"]["lab"].upper(),
        "LFT REPORT (synthetic demo data)",
        f"Date: {when}",
        "Patient: Demo Patient",
        "",
        f"{'TEST':<22}{'RESULT':>7} {'UNIT':<6} REFERENCE",
    ]
    for row in rows:
        texts.append(
            f"{row['raw_name']:<22}{_fmt(row['value']):>7} {row['unit']:<6} "
            f"Ref: {_range_text(row['ref_low'], row['ref_high'])}"
        )
    return [(50, 740 - 16 * i, text, "F3", 10) for i, text in enumerate(texts)]


def _render_c(report: dict, rows: list[dict]) -> list[Line]:
    """Layout C: value, H/L flag and 'normal range' columns."""
    xs = (50, 250, 330, 380)
    lines = _header(report)
    y = 650
    lines += [
        (x, y, head, "F2", 10)
        for x, head in zip(xs, ("Test", "Value (unit)", "Flag", "Normal Range"), strict=True)
    ]
    for row in rows:
        y -= 22
        flag = ""
        if row["value"] > row["ref_high"]:
            flag = "H"
        elif row["ref_low"] is not None and row["value"] < row["ref_low"]:
            flag = "L"
        cells = (
            row["raw_name"],
            f"{_fmt(row['value'])} {row['unit']}",
            flag,
            _range_text(row["ref_low"], row["ref_high"]),
        )
        lines += [(x, y, text, "F1", 10) for x, text in zip(xs, cells, strict=True)]
    return lines


RENDERERS = {"A": _render_a, "B": _render_b, "C": _render_c}


def _escape(text: str) -> bytes:
    """Encode text for a PDF string literal (WinAnsi) and escape special characters."""
    data = text.encode("cp1252")
    return data.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def build_pdf(lines: list[Line]) -> bytes:
    """Build a one-page PDF with a real text layer from positioned text lines."""
    content = b"\n".join(
        b"BT /%s %d Tf %d %d Td (" % (font.encode(), size, x, y) + _escape(text) + b") Tj ET"
        for x, y, text, font, size in lines
    )
    refs = " ".join(f"/{key} {5 + i} 0 R" for i, key in enumerate(FONTS))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        f"/Resources << /Font << {refs} >> >> >>".encode(),
        b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
        *(
            f"<< /Type /Font /Subtype /Type1 /BaseFont /{name} "
            f"/Encoding /WinAnsiEncoding >>".encode()
            for name in FONTS.values()
        ),
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    for offset in offsets:
        out += b"%010d 00000 n \n" % offset
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (
        len(objects) + 1,
        xref,
    )
    return bytes(out)


def main(
    out_dir: Path = config.SYNTHETIC_REPORTS_DIR, labels_dir: Path = config.LABELS_DIR
) -> list[Path]:
    """Write every synthetic PDF and its label JSON, returning the PDF paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    labels_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for report in REPORTS:
        rows = _rows(report)
        stem = f"{report['member']}_{report['date']}_{report['layout']}"
        pdf_path = out_dir / f"{stem}.pdf"
        pdf_path.write_bytes(build_pdf(RENDERERS[report["layout"]](report, rows)))
        label = {
            "file": pdf_path.name,
            "layout": report["layout"],
            "member": MEMBERS[report["member"]],
            "lab_name": LAYOUTS[report["layout"]]["lab"],
            "report_date": report["date"],
            "results": rows,
        }
        (labels_dir / f"{stem}.json").write_text(
            json.dumps(label, indent=2) + "\n", encoding="utf-8"
        )
        paths.append(pdf_path)
    return paths


if __name__ == "__main__":
    written = main()
    print(f"wrote {len(written)} PDFs to {config.SYNTHETIC_REPORTS_DIR}")
