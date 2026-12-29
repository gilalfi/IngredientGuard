"""Seed the Market-BI snapshot by batch-scoring Open Food Facts Israel
products against the deterministic engine.

Writes three files to `web/api/app/snapshots/market/`:

* ``market_category_summary.json``  — per-category score / NOVA
   distribution, added-sugar + palm-oil prevalence, and a count of
   NOVA-4 products that would *not* trigger Israel's MoH red-sticker
   thresholds.
* ``market_top_offenders.json``     — the worst-scoring products per
   category (public catalogue data — names are visible).
* ``manifest.json``                 — generated_at, source filename,
   category count, total products, k-anonymity floor.

The ``v_bi_*`` user-telemetry snapshots are untouched: this tool runs
alongside them, writing to a separate `market/` subdirectory so the
default redaction rules (``raw_text`` dropped, ``occurrences >= 5``
on `v_bi_unmatched_hotlist`) still hold for the observability tab.

MoH 2026 red-sticker thresholds (Israel Nutrition Labeling Reg.):
    sugars_100g      >= 22.5
    sodium           >= 600 mg  (salt_100g >= 1.5)
    saturated-fat    >= 5.0

Flags ``red_sticker_free_nova_4`` when a NOVA-4 product stays *below*
every threshold — surfaces ultra-processed foods consumers may not
realise are ultra-processed because the packaging has no warning.

Invocation::

    PYTHONPATH=pipeline python tools/seed_public_snapshots.py \\
        --products data/public/off-israel.json \\
        --out web/api/app/snapshots/market
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from ingredientguard.analyze import AnalysisOptions, analyze_text
from ingredientguard.product_input import ProductInfo, product_from_json
from ingredientguard.scoring import HealthProfile
from ingredientguard.store import DatasetStore


# ---------------------------------------------------------------- constants


REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DATASET = REPO_ROOT / "data" / "samples"
DEFAULT_OUT = REPO_ROOT / "web" / "api" / "app" / "snapshots" / "market"
SCHEMA_VERSION = 1

# MoH red-sticker thresholds (per 100 g). A product is red-stickered
# when it crosses *any* of these — "red-sticker-free" means it stays
# below all three.
MOH_SUGARS_100G = 22.5
MOH_SALT_100G = 1.5
MOH_SAT_FAT_100G = 5.0

# Worst N products surfaced per category in the top-offenders table.
TOP_OFFENDERS_PER_CATEGORY = 5

# Categories we care about for the Market view. Anything outside the
# allow-list rolls up into "other" so single-product rare categories
# don't clutter the UI (and don't create k-anonymity concerns).
CATEGORY_ALLOWLIST: tuple[str, ...] = (
    "sodas", "snacks", "baked", "sweetener", "dairy", "cereal", "sauce",
    "spread", "beverage", "yogurt", "cookie", "chocolate", "bread",
    "cheese", "meat", "fat_oil",
)


# ---------------------------------------------------------------- types


@dataclass
class CategoryAgg:
    category: str
    product_count: int = 0
    grade_counts: dict[str, int] = field(default_factory=lambda: {g: 0 for g in "ABCDE"})
    nova_counts: dict[str, int] = field(default_factory=lambda: {str(n): 0 for n in (1, 2, 3, 4)})
    with_added_sugar: int = 0
    with_palm_oil: int = 0
    red_sticker_free_nova_4: int = 0

    def to_json(self) -> dict:
        return {
            "category": self.category,
            "product_count": self.product_count,
            "grade_counts": dict(self.grade_counts),
            "nova_counts": dict(self.nova_counts),
            "with_added_sugar": self.with_added_sugar,
            "with_palm_oil": self.with_palm_oil,
            "red_sticker_free_nova_4": self.red_sticker_free_nova_4,
        }


# ---------------------------------------------------------------- scoring


def _canonical_category(info: ProductInfo) -> str:
    """Map OFF `categories_tags` to our allow-list. Keeps the Market
    view free of single-product categories and avoids leaking long
    OFF taxonomy paths into user-facing charts."""
    raw = (info.category or "").lower()
    if not raw:
        return "other"
    for allowed in CATEGORY_ALLOWLIST:
        if allowed in raw:
            return allowed
    return "other"


def _has_flag(report: dict, flag: str) -> bool:
    for row in report.get("ingredients", []):
        entry = row.get("entry") or {}
        if flag in (entry.get("flags") or []):
            return True
    return False


def _report_nova(report: dict) -> int:
    """Highest NOVA across matched, non-neutral ingredients."""
    best = 0
    for row in report.get("ingredients", []):
        entry = row.get("entry") or {}
        nova = entry.get("nova")
        if isinstance(nova, int) and nova > best:
            best = nova
    return best


def _is_red_sticker_free(nutriments: dict | None) -> bool:
    """A NOVA-4 product is "red-sticker-free" when it stays *below*
    every MoH threshold. Missing nutriments are treated as unknown
    (returns False — we can't claim free of red stickers)."""
    if not nutriments:
        return False
    sugars = nutriments.get("sugars_100g")
    salt = nutriments.get("salt_100g")
    sat_fat = nutriments.get("saturated-fat_100g")
    if sugars is None or salt is None or sat_fat is None:
        return False
    return (
        float(sugars) < MOH_SUGARS_100G
        and float(salt) < MOH_SALT_100G
        and float(sat_fat) < MOH_SAT_FAT_100G
    )


def _score_products(
    products: Iterable[dict],
    store: DatasetStore,
    limit: int | None = None,
) -> tuple[dict[str, CategoryAgg], list[dict]]:
    """Return (per-category aggregates, list of top-offender candidates).

    Each scored product contributes one row to its category's agg.
    The candidate list is sorted by ascending score; the caller keeps
    the worst N per category.
    """
    aggs: dict[str, CategoryAgg] = defaultdict(lambda: CategoryAgg(category=""))
    offenders: list[dict] = []
    options = AnalysisOptions(profile=HealthProfile(), locale="auto")
    seen = 0
    for raw in products:
        if limit is not None and seen >= limit:
            break
        try:
            text, info = product_from_json(raw)
        except Exception:
            continue
        try:
            report = analyze_text(text, store, options, info)
        except Exception:
            continue
        category = _canonical_category(info)
        agg = aggs.setdefault(category, CategoryAgg(category=category))
        agg.category = category
        agg.product_count += 1
        agg.grade_counts[report["grade"]] = agg.grade_counts.get(report["grade"], 0) + 1
        nova = _report_nova(report)
        if 1 <= nova <= 4:
            agg.nova_counts[str(nova)] = agg.nova_counts.get(str(nova), 0) + 1
        if _has_flag(report, "added_sugar"):
            agg.with_added_sugar += 1
        if _has_flag(report, "palm_oil"):
            agg.with_palm_oil += 1
        if nova == 4 and _is_red_sticker_free(info.nutriments):
            agg.red_sticker_free_nova_4 += 1
        offenders.append({
            "category": category,
            "product_name": info.name or "(unnamed)",
            "barcode": info.barcode,
            "score": int(report["score"]),
            "grade": report["grade"],
            "nova": nova,
            "flags": sorted({
                f
                for row in report.get("ingredients", [])
                for f in ((row.get("entry") or {}).get("flags") or [])
                if f in ("added_sugar", "palm_oil", "trans_fat", "ultra_processed_marker", "refined_oil")
            }),
        })
        seen += 1
    return aggs, offenders


def _top_offenders_per_category(candidates: list[dict], per_category: int) -> list[dict]:
    """Keep at most `per_category` lowest-scoring products per category."""
    by_cat: dict[str, list[dict]] = defaultdict(list)
    for row in sorted(candidates, key=lambda r: r["score"]):
        by_cat[row["category"]].append(row)
    out: list[dict] = []
    for category, rows in by_cat.items():
        out.extend(rows[:per_category])
    out.sort(key=lambda r: (r["category"], r["score"]))
    return out


# ---------------------------------------------------------------- IO


def _load_products(path: Path) -> list[dict]:
    """Accepts either a JSON array of products or NDJSON (one product
    per line). OFF dumps come in both shapes."""
    text = path.read_text(encoding="utf-8")
    first = text.lstrip()[:1]
    if first == "[":
        payload = json.loads(text)
        return payload if isinstance(payload, list) else []
    out: list[dict] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            product = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(product, dict):
            out.append(product)
    return out


def _write_json(path: Path, payload: dict | list) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def build_snapshots(
    products: list[dict],
    store: DatasetStore,
    *,
    source: str,
    limit: int | None = None,
) -> tuple[dict, dict, dict]:
    """Returns (category_summary_payload, top_offenders_payload, manifest)."""
    aggs, offenders = _score_products(products, store, limit=limit)
    top = _top_offenders_per_category(offenders, TOP_OFFENDERS_PER_CATEGORY)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    categories_payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "categories": sorted(
            (a.to_json() for a in aggs.values()),
            key=lambda c: (-c["product_count"], c["category"]),
        ),
        "moh_thresholds": {
            "sugars_100g": MOH_SUGARS_100G,
            "salt_100g": MOH_SALT_100G,
            "saturated_fat_100g": MOH_SAT_FAT_100G,
        },
    }
    offenders_payload = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "offenders": top,
    }
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": generated_at,
        "source": source,
        "kind": "market",
        "category_count": len(aggs),
        "product_count": sum(a.product_count for a in aggs.values()),
        "dataset_version": store.version,
        "moh_thresholds_per_100g": {
            "sugars_g": MOH_SUGARS_100G,
            "salt_g": MOH_SALT_100G,
            "saturated_fat_g": MOH_SAT_FAT_100G,
        },
    }
    return categories_payload, offenders_payload, manifest


# ---------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Seed the Market-BI public-catalogue snapshot.")
    parser.add_argument("--products", required=True, help="OFF Israel JSON file (array or NDJSON).")
    parser.add_argument("--dataset", default=str(DEFAULT_DATASET), help="DatasetStore path (dir / JSON / .sqlite).")
    parser.add_argument("--out", default=str(DEFAULT_OUT), help="Output directory for market_*.json + manifest.json.")
    parser.add_argument("--limit", type=int, default=None, help="Cap products scored (debug / tests).")
    parser.add_argument("--dry-run", action="store_true", help="Score + aggregate but do not write files.")
    args = parser.parse_args(argv)

    products_path = Path(args.products).resolve()
    if not products_path.exists():
        parser.error(f"products file not found: {products_path}")
    store = DatasetStore.load(args.dataset)

    products = _load_products(products_path)
    categories_payload, offenders_payload, manifest = build_snapshots(
        products,
        store,
        source=products_path.name,
        limit=args.limit,
    )

    if args.dry_run:
        print(f"[dry-run] {manifest['product_count']} products / {manifest['category_count']} categories")
        return 0

    out_dir = Path(args.out).resolve()
    _write_json(out_dir / "market_category_summary.json", categories_payload)
    _write_json(out_dir / "market_top_offenders.json", offenders_payload)
    _write_json(out_dir / "manifest.json", manifest)
    print(
        f"seed_public_snapshots: {manifest['product_count']} products, "
        f"{manifest['category_count']} categories -> {out_dir}"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
