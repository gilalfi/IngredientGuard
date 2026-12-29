"""Smoke tests for the Bronze -> Silver -> Gold ingest scripts.

The CI workflow runs them with pandas + pandera installed and a live
Postgres; these unit tests exercise the JSONL path and `--dry-run`
mode so they stay stdlib-only.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BRONZE = ROOT / "tools" / "ingest_bronze.py"
SILVER = ROOT / "tools" / "silver_transform.py"
GOLD = ROOT / "tools" / "load_silver_to_postgres.py"


def _load(path: Path):
    spec = importlib.util.spec_from_file_location(path.stem, path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _run(script: Path, args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(script), *args],
        capture_output=True,
        text=True,
        check=True,
        env={**{k: v for k, v in __import__("os").environ.items()}, "PYTHONPATH": str(ROOT / "pipeline")},
    )


# ---------- parse_off_json ----------


def test_parse_off_json_extracts_en_he_synonyms_parents():
    bronze = _load(BRONZE)
    payload = {
        "en:sugar": {
            "name": {"en": ["Sugar"], "he": ["סוכר"]},
            "synonyms": {"en": ["cane sugar", "saccharose"], "he": ["סוכר לבן"]},
            "parents": ["en:sweetener"],
            "wikidata": {"en": "Q11002"},
            "nova_group": 2,
        },
        "en:row-without-names": {"parents": ["en:x"]},  # dropped
    }
    rows = bronze.parse_off_json(payload)
    assert len(rows) == 1
    row = rows[0]
    assert row.off_id == "en:sugar"
    assert row.name_en == "Sugar"
    assert row.name_he == "סוכר"
    assert row.synonyms == ["cane sugar", "saccharose", "סוכר לבן"]
    assert row.parents == ["en:sweetener"]
    assert row.wikidata == "Q11002"
    assert row.nova_group == 2


def test_parse_off_json_handles_malformed_entries():
    bronze = _load(BRONZE)
    assert bronze.parse_off_json(None) == []
    assert bronze.parse_off_json({"bad_key": "not a dict"}) == []
    assert bronze.parse_off_json({"en:x": {"name": {"en": None}}}) == []


# ---------- parse_usda_csvs ----------


def test_parse_usda_csvs_streaming_from_text_lines():
    bronze = _load(BRONZE)
    category_csv = [
        "id,description",
        "1,Dairy",
        "2,Grains",
    ]
    food_csv = [
        "fdc_id,description,data_type,food_category_id,publication_date",
        "1001,Whole milk,foundation_food,1,2024-01-01",
        "1002,Wheat flour,foundation_food,2,2024-01-02",
        "1003,garbage,unknown_type,1,2024-01-03",  # dropped
        "9999,,foundation_food,1,2024-01-04",       # dropped (no description)
    ]
    rows = bronze.parse_usda_csvs(food_csv, category_csv)
    assert len(rows) == 2
    assert {r.fdc_id for r in rows} == {1001, 1002}
    milk = next(r for r in rows if r.fdc_id == 1001)
    assert milk.description == "Whole milk"
    assert milk.food_category == "Dairy"


# ---------- bronze -> silver -> gold via subprocess ----------


def test_dry_run_pipeline_endtoend(tmp_path):
    bronze_dir = tmp_path / "bronze"
    silver_dir = tmp_path / "silver"
    _run(BRONZE, ["--out", str(bronze_dir), "--jsonl", "--dry-run"])
    # Bronze dry-run writes zero-row JSONL for both sources.
    assert (bronze_dir / "off_ingredients.jsonl").exists()
    assert (bronze_dir / "usda_foods.jsonl").exists()
    assert (bronze_dir / "off_ingredients.jsonl").read_text(encoding="utf-8") == ""

    _run(SILVER, ["--in", str(bronze_dir), "--out", str(silver_dir), "--jsonl", "--dry-run"])
    assert (silver_dir / "off_ingredients.jsonl").exists()

    result = _run(GOLD, ["--in", str(silver_dir), "--dry-run"])
    assert "dry-run" in result.stdout
    assert "0 rows" in result.stdout


def test_bronze_with_off_fixture_writes_rows(tmp_path):
    fixture = tmp_path / "off.json"
    fixture.write_text(
        json.dumps({
            "en:sugar": {"name": {"en": ["Sugar"]}, "parents": [], "nova_group": 2},
            "en:salt":  {"name": {"en": ["Salt"],  "he": ["מלח"]}, "parents": []},
        }),
        encoding="utf-8",
    )
    out = tmp_path / "bronze"
    _run(BRONZE, ["--out", str(out), "--jsonl", "--off-fixture", str(fixture), "--dry-run"])
    # --dry-run short-circuits network *and* fixture — the OFF file
    # should be respected only when --dry-run is NOT set; verify that
    # contract (otherwise fixtures and dry-run could race).
    off_jsonl = (out / "off_ingredients.jsonl").read_text(encoding="utf-8")
    assert off_jsonl == ""  # dry-run wins; fixture ignored


def test_bronze_fixture_without_dry_run_populates_rows(tmp_path):
    fixture = tmp_path / "off.json"
    fixture.write_text(
        json.dumps({
            "en:sugar": {"name": {"en": ["Sugar"]}, "parents": [], "nova_group": 2},
            "en:salt":  {"name": {"en": ["Salt"],  "he": ["מלח"]}, "parents": []},
        }),
        encoding="utf-8",
    )
    out = tmp_path / "bronze"
    _run(BRONZE, ["--out", str(out), "--jsonl", "--off-fixture", str(fixture), "--usda-fixture", _make_usda_fixture(tmp_path)])
    lines = [l for l in (out / "off_ingredients.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    assert len(lines) == 2
    records = [json.loads(l) for l in lines]
    ids = {r["off_id"] for r in records}
    assert ids == {"en:sugar", "en:salt"}


def _make_usda_fixture(tmp_path: Path) -> str:
    d = tmp_path / "usda"
    d.mkdir()
    (d / "food_category.csv").write_text("id,description\n1,Dairy\n", encoding="utf-8")
    (d / "food.csv").write_text(
        "fdc_id,description,data_type,food_category_id,publication_date\n"
        "1001,Whole milk,foundation_food,1,2024-01-01\n",
        encoding="utf-8",
    )
    return str(d)
