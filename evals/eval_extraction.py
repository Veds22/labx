"""Eval: field-level extraction accuracy on the synthetic PDFs versus ground-truth labels.

Needs a live GROQ_API_KEY and reads data/synthetic_reports against data/labels. Run:
    uv run python evals/eval_extraction.py
"""

import json
import math
import re
import sys
from pathlib import Path

from labx import config
from labx.extraction.pipeline import run_extraction

PDF_DIR = config.SYNTHETIC_REPORTS_DIR
RESULTS = Path(__file__).with_name("results.md")
START, END = "<!-- extraction:start -->", "<!-- extraction:end -->"
FIELDS = ("value", "unit", "ref_low", "ref_high")


def extract(pdf_path: Path) -> list[dict]:
    """Run the real extraction pipeline on a PDF; return one dict per recognised row."""
    outcome = run_extraction(pdf_path)
    if outcome.report is None:
        raise RuntimeError(f"{pdf_path.name}: {outcome.error}")
    return [
        {"test_id": r.test_id, "value": r.value, "unit": r.unit,
         "ref_low": r.ref_low, "ref_high": r.ref_high}
        for r in outcome.report.results
        if r.test_id
    ]  # fmt: skip


def load_truth(pdf_path: Path) -> list[dict]:
    """Return the ground-truth rows labelled for a PDF, in the same shape as extract()."""
    label = json.loads((config.LABELS_DIR / f"{pdf_path.stem}.json").read_text(encoding="utf-8"))
    return [
        {k: row[k] for k in ("test_id", "value", "unit", "ref_low", "ref_high")}
        for row in label["results"]
    ]


def _same(a: object, b: object) -> bool:
    """Compare two field values, numbers with a small tolerance and text ignoring case."""
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(float(a), float(b), rel_tol=1e-6, abs_tol=1e-9)
    return str(a).strip().lower() == str(b).strip().lower()


def score(predicted: list[dict], truth: list[dict]) -> dict[str, int]:
    """Count found, missed and extra rows, and correct fields among the found rows."""
    pred = {row["test_id"]: row for row in predicted}
    counts = {"truth_rows": len(truth), "found": 0, "missed": 0, "extra": 0}
    counts |= {f"{f}_correct": 0 for f in FIELDS} | {"all_fields_correct": 0}
    for row in truth:
        got = pred.get(row["test_id"])
        if got is None:
            counts["missed"] += 1
            continue
        counts["found"] += 1
        hits = [_same(got.get(f), row.get(f)) for f in FIELDS]
        for field, hit in zip(FIELDS, hits, strict=True):
            counts[f"{field}_correct"] += hit
        counts["all_fields_correct"] += all(hits)
    counts["extra"] = len(set(pred) - {r["test_id"] for r in truth})
    return counts


def _pct(part: int, whole: int) -> str:
    """Format a percentage, or n/a when there is nothing to divide by."""
    return f"{100 * part / whole:.1f}%" if whole else "n/a"


def render(per_file: dict[str, dict[str, int]]) -> str:
    """Render the per-file and overall metrics as a markdown section."""
    total = {k: sum(c[k] for c in per_file.values()) for k in next(iter(per_file.values()))}
    lines = [
        "## Extraction accuracy (synthetic reports, live model)\n",
        f"{len(per_file)} PDFs, {total['truth_rows']} ground-truth rows.\n",
        "| Metric | Result |\n|---|---|",
        f"| Rows found (recall) | {_pct(total['found'], total['truth_rows'])} |",
        f"| Rows missed | {total['missed']} |",
        f"| Extra rows not in truth | {total['extra']} |",
    ]
    lines += [
        f"| {f} correct (of found rows) | {_pct(total[f + '_correct'], total['found'])} |"
        for f in FIELDS
    ]
    lines += [
        f"| Row fully correct (of found rows) "
        f"| {_pct(total['all_fields_correct'], total['found'])} |",
        "\n| PDF | Found | Missed | Extra | Fully correct |\n|---|---|---|---|---|",
    ]
    lines += [
        f"| {name} | {c['found']}/{c['truth_rows']} | {c['missed']} | {c['extra']} "
        f"| {c['all_fields_correct']} |"
        for name, c in per_file.items()
    ]
    return "\n".join(lines) + "\n"


def write_section(section: str, path: Path = RESULTS) -> None:
    """Insert or replace the extraction section inside results.md."""
    block = f"{START}\n{section}{END}\n"
    text = path.read_text(encoding="utf-8") if path.exists() else "# Eval results\n\n"
    pattern = re.compile(f"{re.escape(START)}.*?{re.escape(END)}\n?", re.S)
    text = (
        pattern.sub(lambda _: block, text)
        if pattern.search(text)
        else text.rstrip() + "\n\n" + block
    )
    path.write_text(text, encoding="utf-8")


def main() -> int:
    """Run the extractor over every synthetic PDF and record the metrics in results.md."""
    if not config.groq_api_key():
        print("GROQ_API_KEY is not set; the extraction eval needs a live model.")
        return 1
    pdfs = sorted(PDF_DIR.glob("*.pdf"))
    if not pdfs:
        print(f"No PDFs in {PDF_DIR}. Run evals/make_synthetic_reports.py first.")
        return 1
    per_file = {pdf.name: score(extract(pdf), load_truth(pdf)) for pdf in pdfs}
    write_section(render(per_file))
    print(f"wrote extraction section to {RESULTS}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
