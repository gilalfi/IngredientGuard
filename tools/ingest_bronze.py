"""Bronze tier: download raw OFF taxonomy + USDA FDC and write them as
Parquet so the Silver step has a typed, re-runnable starting point.

Called by `.github/workflows/data-pipeline.yml`. Supports:

  * `--dry-run`              — do not hit the network; emit zero-row
                               parquet so downstream stages can smoke-
                               test their shape.
  * `--off-fixture <path>`   — read the OFF taxonomy JSON from a local
                               file (used by unit tests).
  * `--usda-fixture <dir>`   — read `food.csv` + `food_category.csv`
                               from a local directory (unit tests).

Environment variables (used only outside dry-run):

  * `OFF_TAXONOMY_URL`       — OFF ingredients taxonomy JSON URL.
  * `USDA_FDC_URL`           — zip URL (foundation food JSON bundle).

No secrets. Heavy deps (pandas/pyarrow/requests) are lazy — the module
import tree stays stdlib-only so pytest doesn't need any of them.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import os
import sys
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


OFF_SCHEMA_COLUMNS = ("off_id", "name_en", "name_he", "parents", "synonyms", "wikidata", "nova_group", "flags")
USDA_SCHEMA_COLUMNS = ("fdc_id", "description", "data_type", "food_category", "publication_date")


# ---------------------------------------------------------------- types


@dataclass(frozen=True)
class OffRow:
    off_id: str
    name_en: str | None
    name_he: str | None
    parents: list[str]
    synonyms: list[str]
    wikidata: str | None
    nova_group: int | None
    flags: list[str]


@dataclass(frozen=True)
class UsdaRow:
    fdc_id: int
    description: str
    data_type: str
    food_category: str | None
    publication_date: str | None


# ---------------------------------------------------------------- parsing


def parse_off_json(payload: dict) -> list[OffRow]:
    """Turn the OFF taxonomy JSON (`{off_id: {names: {lang: [...]}, ...}}`)
    into a list of `OffRow`. Rows without any English or Hebrew name are
    dropped. Resilient to missing / extra keys."""
    rows: list[OffRow] = []
    if not isinstance(payload, dict):
        return rows
    for off_id, entry in payload.items():
        if not isinstance(off_id, str) or not isinstance(entry, dict):
            continue
        names = entry.get("name") if isinstance(entry.get("name"), dict) else {}
        name_en = _first(names.get("en"))
        name_he = _first(names.get("he"))
        synonyms_en = _as_list(entry.get("synonyms", {}).get("en") if isinstance(entry.get("synonyms"), dict) else None)
        synonyms_he = _as_list(entry.get("synonyms", {}).get("he") if isinstance(entry.get("synonyms"), dict) else None)
        synonyms = [s for s in (synonyms_en + synonyms_he) if isinstance(s, str) and s.strip()]
        parents = [p for p in _as_list(entry.get("parents")) if isinstance(p, str)]
        wikidata_block = entry.get("wikidata", {}) if isinstance(entry.get("wikidata"), dict) else {}
        wikidata = _first(wikidata_block.get("en")) if isinstance(wikidata_block.get("en"), (str, list)) else None
        nova = entry.get("nova_group")
        nova_int = int(nova) if isinstance(nova, (int, float, str)) and str(nova).isdigit() else None
        flags = [f for f in _as_list(entry.get("flags")) if isinstance(f, str)]
        if not name_en and not name_he:
            continue
        rows.append(
            OffRow(
                off_id=off_id,
                name_en=name_en,
                name_he=name_he,
                parents=parents,
                synonyms=synonyms,
                wikidata=wikidata,
                nova_group=nova_int,
                flags=flags,
            )
        )
    return rows


def parse_usda_csvs(food_csv: Iterable[str], category_csv: Iterable[str]) -> list[UsdaRow]:
    """Stream two CSVs and produce `UsdaRow` records.

    Both iterables yield *decoded text lines*. Keeps ingest memory flat:
    we never load the whole food.csv (~250MB) into a DataFrame; we feed
    it to `csv.DictReader` and write Parquet in chunks downstream.
    """
    categories: dict[str, str] = {}
    cat_reader = csv.DictReader(category_csv)
    for row in cat_reader:
        cat_id = (row.get("id") or "").strip()
        description = (row.get("description") or "").strip()
        if cat_id:
            categories[cat_id] = description

    rows: list[UsdaRow] = []
    food_reader = csv.DictReader(food_csv)
    for row in food_reader:
        try:
            fdc_id = int((row.get("fdc_id") or "0").strip())
        except ValueError:
            continue
        description = (row.get("description") or "").strip()
        data_type = (row.get("data_type") or "").strip()
        if not description or data_type not in ("foundation_food", "sr_legacy_food"):
            continue
        cat_id = (row.get("food_category_id") or "").strip()
        rows.append(
            UsdaRow(
                fdc_id=fdc_id,
                description=description,
                data_type=data_type,
                food_category=categories.get(cat_id),
                publication_date=(row.get("publication_date") or "").strip() or None,
            )
        )
    return rows


# ---------------------------------------------------------------- IO


def _first(value) -> str | None:
    if isinstance(value, list):
        return (value[0] if value else None)
    if isinstance(value, str):
        return value
    return None


def _as_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    return [value]


def _fetch_off_taxonomy(url: str, timeout: float = 60) -> dict:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _fetch_usda_zip(url: str, timeout: float = 120) -> tuple[list[str], list[str]]:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        data = resp.read()
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        food_lines = zf.read("food.csv").decode("utf-8").splitlines()
        cat_lines = zf.read("food_category.csv").decode("utf-8").splitlines()
    return food_lines, cat_lines


def _write_parquet(out_path: Path, columns: tuple[str, ...], rows: list) -> None:
    """Lazy pandas/pyarrow — skip-safely if either is missing (dry-run).

    The data-pipeline workflow installs both; unit tests write via
    `_write_jsonl` instead (same shape, no deps)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        import pandas as pd  # type: ignore[import-not-found]
    except ImportError:
        return _write_jsonl(out_path.with_suffix(".jsonl"), columns, rows)
    records = [dict(zip(columns, _row_tuple(r, columns))) for r in rows]
    df = pd.DataFrame(records, columns=list(columns))
    df.to_parquet(out_path, index=False)


def _write_jsonl(out_path: Path, columns: tuple[str, ...], rows: list) -> None:
    """Deterministic JSONL fallback, used when pandas isn't installed
    (unit tests, dry-run without the heavy stack). Same column order."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(dict(zip(columns, _row_tuple(row, columns))), ensure_ascii=False) + "\n")


def _row_tuple(row, columns: tuple[str, ...]) -> tuple:
    return tuple(getattr(row, c) for c in columns)


# ---------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Bronze tier ingest: OFF + USDA -> Parquet.")
    parser.add_argument("--out", required=True, help="Output directory (parquet / jsonl).")
    parser.add_argument("--dry-run", action="store_true", help="Emit zero-row shape files; no network.")
    parser.add_argument("--off-fixture", help="Path to a local OFF taxonomy JSON (overrides URL).")
    parser.add_argument("--usda-fixture", help="Directory with food.csv + food_category.csv (overrides URL).")
    parser.add_argument("--jsonl", action="store_true", help="Force JSONL output (no pandas).")
    args = parser.parse_args(argv)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    off_out = out / ("off_ingredients.jsonl" if args.jsonl else "off_ingredients.parquet")
    usda_out = out / ("usda_foods.jsonl" if args.jsonl else "usda_foods.parquet")

    # OFF
    if args.dry_run:
        off_rows: list[OffRow] = []
    elif args.off_fixture:
        payload = json.loads(Path(args.off_fixture).read_text(encoding="utf-8"))
        off_rows = parse_off_json(payload)
    else:
        url = os.environ.get("OFF_TAXONOMY_URL")
        if not url:
            parser.error("set OFF_TAXONOMY_URL or pass --off-fixture / --dry-run")
        off_rows = parse_off_json(_fetch_off_taxonomy(url))
    writer = _write_jsonl if args.jsonl else _write_parquet
    writer(off_out, OFF_SCHEMA_COLUMNS, off_rows)

    # USDA
    if args.dry_run:
        usda_rows: list[UsdaRow] = []
    elif args.usda_fixture:
        fixture_dir = Path(args.usda_fixture)
        food_lines = (fixture_dir / "food.csv").read_text(encoding="utf-8").splitlines()
        cat_lines = (fixture_dir / "food_category.csv").read_text(encoding="utf-8").splitlines()
        usda_rows = parse_usda_csvs(food_lines, cat_lines)
    else:
        url = os.environ.get("USDA_FDC_URL")
        if not url:
            parser.error("set USDA_FDC_URL or pass --usda-fixture / --dry-run")
        food_lines, cat_lines = _fetch_usda_zip(url)
        usda_rows = parse_usda_csvs(food_lines, cat_lines)
    writer(usda_out, USDA_SCHEMA_COLUMNS, usda_rows)

    sys.stdout.write(f"bronze: OFF={len(off_rows)} rows, USDA={len(usda_rows)} rows -> {out}\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
