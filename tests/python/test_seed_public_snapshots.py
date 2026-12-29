"""tools/seed_public_snapshots.py — aggregation + MoH thresholds +
manifest shape. Runs against the bundled sample dataset so no network
or fixture downloads are needed."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "seed_public_snapshots.py"
SAMPLES = ROOT / "data" / "samples"
PRODUCTS = SAMPLES / "products"


@pytest.fixture(scope="module")
def seed_module():
    spec = importlib.util.spec_from_file_location("seed_public_snapshots", TOOL)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def bundled_products() -> list[dict]:
    products = []
    for p in sorted(PRODUCTS.glob("*.json")):
        products.append(json.loads(p.read_text(encoding="utf-8")))
    return products


# ---------- unit: thresholds ----------


def test_red_sticker_free_detection(seed_module):
    is_free = seed_module._is_red_sticker_free
    # Below every threshold → red-sticker-free.
    assert is_free({"sugars_100g": 5.0, "salt_100g": 0.5, "saturated-fat_100g": 2.0}) is True
    # Any single threshold crossed → not free.
    assert is_free({"sugars_100g": 30.0, "salt_100g": 0.5, "saturated-fat_100g": 2.0}) is False
    assert is_free({"sugars_100g": 5.0, "salt_100g": 2.0, "saturated-fat_100g": 2.0}) is False
    assert is_free({"sugars_100g": 5.0, "salt_100g": 0.5, "saturated-fat_100g": 6.0}) is False
    # Missing nutriments → conservative False (can't claim it's free).
    assert is_free(None) is False
    assert is_free({}) is False
    assert is_free({"sugars_100g": 5.0}) is False


def test_category_mapping_uses_allowlist(seed_module):
    from ingredientguard.product_input import ProductInfo

    canonical = seed_module._canonical_category
    assert canonical(ProductInfo(category="en:sodas")) == "sodas"
    assert canonical(ProductInfo(category="dairies, cheeses")) == "cheese"
    assert canonical(ProductInfo(category=None)) == "other"
    assert canonical(ProductInfo(category="en:completely-unlisted-group")) == "other"


# ---------- integration: build_snapshots against the bundled samples ----------


def test_build_snapshots_shape(seed_module, bundled_products):
    from ingredientguard.store import DatasetStore

    store = DatasetStore.load(SAMPLES)
    summary, offenders, manifest = seed_module.build_snapshots(
        bundled_products,
        store,
        source="bundled-samples.json",
    )
    # Manifest shape.
    assert manifest["schema_version"] == seed_module.SCHEMA_VERSION
    assert manifest["source"] == "bundled-samples.json"
    assert manifest["kind"] == "market"
    assert manifest["product_count"] == len(bundled_products)
    assert manifest["category_count"] > 0
    assert "moh_thresholds_per_100g" in manifest
    # Category summary: sorted by product_count descending.
    counts = [c["product_count"] for c in summary["categories"]]
    assert counts == sorted(counts, reverse=True)
    # Every category row has the four count buckets.
    for row in summary["categories"]:
        assert set(row["grade_counts"]) == {"A", "B", "C", "D", "E"}
        assert set(row["nova_counts"]) == {"1", "2", "3", "4"}
        assert row["product_count"] == sum(row["grade_counts"].values())
    # Top offenders: one row per entry, sorted (category asc, score asc).
    if offenders["offenders"]:
        sorted_offenders = sorted(
            offenders["offenders"], key=lambda r: (r["category"], r["score"])
        )
        assert offenders["offenders"] == sorted_offenders


def test_offenders_respects_per_category_cap(seed_module, bundled_products):
    from ingredientguard.store import DatasetStore

    store = DatasetStore.load(SAMPLES)
    # Replicate the bundled set 10× so each category has >5 products.
    products = []
    for i in range(10):
        for p in bundled_products:
            copy = json.loads(json.dumps(p))
            if "code" in copy:
                copy["code"] = f"{copy.get('code', '0')}-{i}"
            if "product_name" in copy:
                copy["product_name"] = f"{copy['product_name']} #{i}"
            products.append(copy)
    _, offenders, _ = seed_module.build_snapshots(products, store, source="replicated.json")
    per_cat_counts: dict[str, int] = {}
    for row in offenders["offenders"]:
        per_cat_counts[row["category"]] = per_cat_counts.get(row["category"], 0) + 1
    assert per_cat_counts
    assert max(per_cat_counts.values()) <= seed_module.TOP_OFFENDERS_PER_CATEGORY


def test_limit_caps_products_scored(seed_module, bundled_products):
    from ingredientguard.store import DatasetStore

    store = DatasetStore.load(SAMPLES)
    _, _, manifest = seed_module.build_snapshots(
        bundled_products, store, source="x.json", limit=3
    )
    assert manifest["product_count"] <= 3


# ---------- CLI: --dry-run ----------


def test_cli_dry_run(seed_module, tmp_path):
    fixture = tmp_path / "products.json"
    fixture.write_text(
        json.dumps([
            {"product_name": "Tiny", "ingredients_text": "water, sugar", "categories_tags": ["en:sodas"]}
        ]),
        encoding="utf-8",
    )
    code = seed_module.main([
        "--products", str(fixture),
        "--out", str(tmp_path / "snap"),
        "--dataset", str(SAMPLES),
        "--dry-run",
    ])
    assert code == 0
    # --dry-run must not write files.
    assert not (tmp_path / "snap").exists() or not any((tmp_path / "snap").iterdir())


def test_cli_writes_expected_files(seed_module, tmp_path):
    fixture = tmp_path / "products.json"
    fixture.write_text(
        json.dumps([
            {"product_name": "Water", "ingredients_text": "water", "categories_tags": ["en:beverage"]}
        ]),
        encoding="utf-8",
    )
    out = tmp_path / "snap"
    code = seed_module.main([
        "--products", str(fixture),
        "--out", str(out),
        "--dataset", str(SAMPLES),
    ])
    assert code == 0
    files = {p.name for p in out.iterdir()}
    assert files == {"market_category_summary.json", "market_top_offenders.json", "manifest.json"}
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["product_count"] == 1
