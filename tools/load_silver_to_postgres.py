"""Gold-tier loader: Silver parquet/JSONL -> Postgres source-tier
tables that dbt then reads as `source('silver', ...)`.

Idempotent — the loader truncates its target tables and bulk-inserts
every time. The Gold job in `.github/workflows/data-pipeline.yml` runs
`dbt run` + `dbt test` after this script finishes, so the final
`dim_ingredient` / `ingredient_alias` marts are rebuilt deterministically.

Supports `--dry-run` for tests and CI smoke runs: parses the Silver
files to validate shape, prints the row count, and exits without
touching Postgres.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Iterable

_SOURCES = (
    ("off_ingredients", "silver_off_ingredients"),
    ("usda_foods", "silver_usda_foods"),
)


_DDL = {
    "silver_off_ingredients": """
        CREATE TABLE IF NOT EXISTS silver_off_ingredients (
            off_id      TEXT PRIMARY KEY,
            name_en     TEXT,
            name_he     TEXT,
            parents     JSONB NOT NULL DEFAULT '[]',
            synonyms    JSONB NOT NULL DEFAULT '[]',
            wikidata    TEXT,
            nova_group  INTEGER,
            flags       JSONB NOT NULL DEFAULT '[]'
        )
    """,
    "silver_usda_foods": """
        CREATE TABLE IF NOT EXISTS silver_usda_foods (
            fdc_id            INTEGER PRIMARY KEY,
            description       TEXT NOT NULL,
            data_type         TEXT NOT NULL,
            food_category     TEXT,
            publication_date  TEXT
        )
    """,
}


_INSERT = {
    "silver_off_ingredients": (
        "INSERT INTO silver_off_ingredients "
        "(off_id, name_en, name_he, parents, synonyms, wikidata, nova_group, flags) "
        "VALUES (%s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s::jsonb)"
    ),
    "silver_usda_foods": (
        "INSERT INTO silver_usda_foods "
        "(fdc_id, description, data_type, food_category, publication_date) "
        "VALUES (%s, %s, %s, %s, %s)"
    ),
}


def _find_input(silver: Path, stem: str) -> Path:
    for ext in (".parquet", ".jsonl"):
        candidate = silver / f"{stem}{ext}"
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"Silver file missing: {silver}/{stem}.(parquet|jsonl)")


def _read(path: Path) -> list[dict]:
    if path.suffix == ".parquet":
        import pandas as pd  # lazy

        df = pd.read_parquet(path)
        return df.to_dict(orient="records")
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _to_row_tuple(table: str, record: dict) -> tuple:
    if table == "silver_off_ingredients":
        return (
            record.get("off_id"),
            record.get("name_en"),
            record.get("name_he"),
            json.dumps(record.get("parents") or [], ensure_ascii=False),
            json.dumps(record.get("synonyms") or [], ensure_ascii=False),
            record.get("wikidata"),
            record.get("nova_group"),
            json.dumps(record.get("flags") or [], ensure_ascii=False),
        )
    if table == "silver_usda_foods":
        return (
            record.get("fdc_id"),
            record.get("description"),
            record.get("data_type"),
            record.get("food_category"),
            record.get("publication_date"),
        )
    raise KeyError(table)


def _dsn_from_env() -> str:
    """Compose a DSN from the standard POSTGRES_* env vars."""
    host = os.environ.get("POSTGRES_HOST", "localhost")
    user = os.environ.get("POSTGRES_USER", "ingredientguard")
    password = os.environ.get("POSTGRES_PASSWORD", "")
    dbname = os.environ.get("POSTGRES_DB", "ingredientguard")
    parts = [f"host={host}", f"user={user}", f"dbname={dbname}"]
    if password:
        parts.append(f"password={password}")
    return " ".join(parts)


def _bulk_load(dsn: str, table: str, rows: Iterable[tuple]) -> int:
    import psycopg  # lazy

    count = 0
    with psycopg.connect(dsn) as conn:
        with conn.cursor() as cur:
            cur.execute(_DDL[table])
            cur.execute(f"TRUNCATE {table}")
            for row in rows:
                cur.execute(_INSERT[table], row)
                count += 1
        conn.commit()
    return count


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load Silver parquet into Postgres source-tier tables.")
    parser.add_argument("--in", dest="input_dir", required=True)
    parser.add_argument("--dsn", default="", help="Postgres DSN; empty => compose from POSTGRES_* env vars.")
    parser.add_argument("--dry-run", action="store_true", help="Validate shape and count rows; do not connect.")
    args = parser.parse_args(argv)

    silver = Path(args.input_dir)
    total = 0
    for silver_stem, table in _SOURCES:
        in_path = _find_input(silver, silver_stem)
        records = _read(in_path)
        rows = [_to_row_tuple(table, r) for r in records]
        if args.dry_run:
            sys.stdout.write(f"[dry-run] {table}: would upsert {len(rows)} rows from {in_path}\n")
            total += len(rows)
            continue
        dsn = args.dsn or _dsn_from_env()
        count = _bulk_load(dsn, table, rows)
        sys.stdout.write(f"{table}: {count} rows loaded\n")
        total += count
    sys.stdout.write(f"gold loader: {total} total rows\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
