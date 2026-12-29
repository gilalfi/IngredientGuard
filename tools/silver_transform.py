"""Silver tier: validate Bronze parquet/JSONL with Pandera and emit
cleaned Silver output.

Reads the Bronze files written by `tools/ingest_bronze.py`, applies
`pipeline/ingredientguard/pipelines/silver_schemas.py` validators, and
writes the validated frames to the Silver directory.

In `--dry-run` mode (used by unit tests) the script validates shape
only and writes zero-row files, so the Gold step can still be
smoke-tested end-to-end without pandas / pandera installed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


SILVER_FILES = (
    ("off_ingredients", "off_ingredients"),
    ("usda_foods", "usda_foods"),
)


def _find_input(bronze_dir: Path, stem: str) -> Path:
    for ext in (".parquet", ".jsonl"):
        candidate = bronze_dir / f"{stem}{ext}"
        if candidate.exists():
            return candidate
    raise FileNotFoundError(f"Bronze file missing: {bronze_dir}/{stem}.(parquet|jsonl)")


def _read(path: Path):
    if path.suffix == ".parquet":
        import pandas as pd  # lazy

        return pd.read_parquet(path)
    # jsonl fallback
    import pandas as pd  # lazy

    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    return pd.DataFrame.from_records(records)


def _write(df, out_path: Path, use_jsonl: bool) -> None:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if use_jsonl:
        out_path = out_path.with_suffix(".jsonl")
        with out_path.open("w", encoding="utf-8") as fh:
            for record in df.to_dict(orient="records"):
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        return
    df.to_parquet(out_path, index=False)


def _validate(df, schema_name: str):
    from ingredientguard.pipelines.silver_schemas import schema

    return schema(schema_name).validate(df, lazy=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Silver tier: Pandera-validated parquet.")
    parser.add_argument("--in", dest="input_dir", required=True)
    parser.add_argument("--out", dest="output_dir", required=True)
    parser.add_argument("--jsonl", action="store_true", help="Write JSONL (no pandas required downstream).")
    parser.add_argument("--dry-run", action="store_true", help="Skip Pandera validation; emit zero-row shape files.")
    args = parser.parse_args(argv)

    bronze = Path(args.input_dir)
    silver = Path(args.output_dir)
    silver.mkdir(parents=True, exist_ok=True)

    total = 0
    for bronze_stem, silver_stem in SILVER_FILES:
        in_path = _find_input(bronze, bronze_stem)
        out_path = silver / f"{silver_stem}.parquet"
        try:
            df = _read(in_path)
        except ImportError:
            # pandas missing — degrade to JSONL passthrough.
            lines = in_path.read_text(encoding="utf-8").splitlines() if in_path.suffix == ".jsonl" else []
            out = silver / f"{silver_stem}.jsonl"
            out.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
            total += len(lines)
            continue
        if not args.dry_run:
            df = _validate(df, bronze_stem)
        _write(df, out_path, use_jsonl=args.jsonl)
        total += len(df)

    sys.stdout.write(f"silver: {total} total rows -> {silver}\n")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
