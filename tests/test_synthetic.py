"""Tests that the synthetic generator matches the KB, stays readable, and seeds cleanly."""

import json
from pathlib import Path

import pytest

import make_synthetic_reports
import seed_demo
from labx import db
from labx.extraction import pdf
from labx.models import Tier
from labx.normalize import normalize_test_name, normalize_unit


@pytest.fixture(scope="module")
def generated(tmp_path_factory) -> tuple[Path, Path]:
    """Generate the synthetic set once into temp folders."""
    out = tmp_path_factory.mktemp("pdfs")
    labels = tmp_path_factory.mktemp("labels")
    make_synthetic_reports.main(out, labels)
    return out, labels


def load_labels(labels_dir: Path) -> list[dict]:
    """Read every label JSON in a folder."""
    return [json.loads(p.read_text(encoding="utf-8")) for p in sorted(labels_dir.glob("*.json"))]


def test_eight_reports_in_three_layouts(generated) -> None:
    """The set has 8 reports covering all three layouts."""
    _, labels_dir = generated
    labels = load_labels(labels_dir)
    assert len(labels) == 8
    assert {label["layout"] for label in labels} == {"A", "B", "C"}


def test_pdfs_have_text_layers_with_printed_names_and_values(generated) -> None:
    """Every PDF is text-based and prints each label's name and value."""
    out, labels_dir = generated
    for label in load_labels(labels_dir):
        text = pdf.extract_text(out / label["file"])
        assert pdf.has_text_layer(text), label["file"]
        for row in label["results"]:
            assert row["raw_name"] in text, (label["file"], row["raw_name"])
            assert f"{row['value']:g}" in text, (label["file"], row["value"])


def test_labels_agree_with_the_kb(generated) -> None:
    """Printed names and units resolve through the KB, so the generator cannot drift."""
    _, labels_dir = generated
    for label in load_labels(labels_dir):
        for row in label["results"]:
            assert normalize_test_name(row["raw_name"]) == row["test_id"], row["raw_name"]
            assert normalize_unit(row["test_id"], row["unit"]) == row["unit"], row["unit"]


def test_seed_loads_history_in_order(generated) -> None:
    """Seeding creates two people whose history is ordered and rule-classified."""
    _, labels_dir = generated
    conn = db.connect(":memory:")
    db.init_db(conn)
    assert seed_demo.seed(conn, labels_dir) == 8
    assert seed_demo.seed(conn, labels_dir) == 0  # idempotent
    asha = next(m for m in db.list_members(conn) if m.name == "Asha (demo)")
    alt = db.get_history(conn, asha.id, "alt")
    assert [h["value"] for h in alt] == [78, 62, 41, 36]
    assert alt[0]["tier"] == Tier.MILD
    assert alt[-1]["tier"] == Tier.NORMAL
    units = {h["unit"] for h in db.get_history(conn, asha.id, "albumin")}
    assert units == {"g/dL", "g/L"}
