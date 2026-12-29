"""Snapshot the `v_bi_*` BI contract into sanitized JSON for public hosting.

    python tools/bi_snapshot.py \\
        --store <globalStorageUri>/telemetry.sqlite \\
        --out web/api/app/snapshots

Writes one `<view>.json` per view plus a `manifest.json`. The output files
are what the future `web/api` serves from `GET /api/bi/{view}` (ADR-0001,
PR W2 → consumed by W4+).

Sanitization rules enforced here (tested in `tests/python/test_bi_snapshot.py`):
  * `raw_text` and `normalized_text` columns are dropped from every view.
    `sample_raw_text` is also dropped — it exists only as a debug column in
    `v_bi_unmatched_hotlist` and could leak user label text.
  * `v_bi_unmatched_hotlist` rows with `occurrences < K_ANONYMITY_FLOOR`
    (default 5) are omitted. This keeps rare tokens — which could be
    attributable to a single user — out of a public-facing dataset.

The store is opened read-only via a SQLite URI, so running the generator
against a live telemetry file is safe.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable, Sequence

BI_VIEWS: tuple[str, ...] = (
    "v_bi_operational",
    "v_bi_coverage",
    "v_bi_unmatched_hotlist",
    "v_bi_lineage_flow",
    "v_bi_score_components",
    "v_bi_dataset_quality",
)

# Columns stripped from every snapshot row, regardless of the source view.
REDACTED_COLUMNS: frozenset[str] = frozenset(
    {"raw_text", "normalized_text", "sample_raw_text"}
)

K_ANONYMITY_FLOOR = 5
K_ANONYMITY_VIEWS: frozenset[str] = frozenset({"v_bi_unmatched_hotlist"})
MANIFEST_NAME = "manifest.json"


# ------------------------------------------------------------------ IO


def _open_readonly(store_path: Path) -> sqlite3.Connection:
    uri = f"file:{store_path.as_posix()}?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    con.row_factory = sqlite3.Row
    return con


def load_rows(con: sqlite3.Connection, view: str) -> list[dict]:
    rows = con.execute(f"SELECT * FROM {view}").fetchall()
    return [dict(r) for r in rows]


# ------------------------------------------------------------------ sanitize


def redact(row: dict) -> dict:
    """Return a copy of `row` with any redacted columns removed."""
    return {k: v for k, v in row.items() if k not in REDACTED_COLUMNS}


def apply_k_anonymity(rows: Iterable[dict], floor: int = K_ANONYMITY_FLOOR) -> list[dict]:
    """Drop rows whose `occurrences` column is below the k-anonymity floor.

    Rows missing the column are treated as unsafe and dropped — the floor
    is enforced conservatively.
    """
    out: list[dict] = []
    for row in rows:
        occurrences = row.get("occurrences")
        if not isinstance(occurrences, int) or occurrences < floor:
            continue
        out.append(row)
    return out


def sanitize_view(view: str, rows: Iterable[dict]) -> list[dict]:
    """Apply all sanitization steps for a single view."""
    redacted = [redact(r) for r in rows]
    if view in K_ANONYMITY_VIEWS:
        redacted = apply_k_anonymity(redacted)
    return redacted


# ------------------------------------------------------------------ orchestrate


def build_snapshots(store_path: Path) -> dict[str, list[dict]]:
    """Read every `v_bi_*` view read-only and return sanitized rows per view."""
    con = _open_readonly(store_path)
    try:
        snapshots: dict[str, list[dict]] = {}
        for view in BI_VIEWS:
            raw_rows = load_rows(con, view)
            snapshots[view] = sanitize_view(view, raw_rows)
        return snapshots
    finally:
        try:
            con.close()
        except Exception:
            pass


def build_manifest(
    snapshots: dict[str, list[dict]],
    *,
    store_path: Path,
    generated_at: str,
    kind: str = "user-telemetry",
) -> dict:
    dataset_version: str | None = None
    quality_rows = snapshots.get("v_bi_dataset_quality") or []
    if quality_rows:
        # Pick the most-used dataset; fall back to the first row.
        quality_rows_sorted = sorted(
            quality_rows,
            key=lambda r: int(r.get("times_used") or 0),
            reverse=True,
        )
        dataset_version = str(quality_rows_sorted[0].get("dataset_version") or "")
    return {
        "generated_at": generated_at,
        "source": store_path.name,  # don't leak the full path
        "schema_version": 1,
        "kind": kind,
        "dataset_version": dataset_version,
        "k_anonymity_floor": K_ANONYMITY_FLOOR,
        "redacted_columns": sorted(REDACTED_COLUMNS),
        "row_counts": {view: len(rows) for view, rows in snapshots.items()},
    }


def write_snapshots(out_dir: Path, snapshots: dict[str, list[dict]], manifest: dict) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for view, rows in snapshots.items():
        target = out_dir / f"{view}.json"
        target.write_text(
            json.dumps(rows, ensure_ascii=False, sort_keys=False, indent=2) + "\n",
            encoding="utf-8",
        )
        written.append(target)
    manifest_path = out_dir / MANIFEST_NAME
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
        encoding="utf-8",
    )
    written.append(manifest_path)
    return written


# ------------------------------------------------------------------ entrypoint


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Snapshot v_bi_* views for public hosting.")
    parser.add_argument("--store", required=True, help="Path to telemetry.sqlite (opened read-only)")
    parser.add_argument(
        "--out",
        required=True,
        help="Output directory (snapshot JSON files + manifest.json are written here).",
    )
    parser.add_argument(
        "--public-catalog",
        action="store_true",
        help=(
            "Tag the manifest as a public-catalogue source (e.g. OFF Israel seeded via "
            "tools/seed_public_snapshots.py) so the frontend can tell apart Market BI "
            "from user-telemetry Data Observability. Strict redaction and the "
            "`occurrences >= 5` k-anonymity floor still apply — the flag never "
            "relaxes privacy."
        ),
    )
    args = parser.parse_args(argv)

    store_path = Path(args.store).resolve()
    if not store_path.exists():
        parser.error(f"store not found: {store_path}")
    out_dir = Path(args.out).resolve()

    snapshots = build_snapshots(store_path)
    generated_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    kind = "public-catalog" if args.public_catalog else "user-telemetry"
    manifest = build_manifest(
        snapshots,
        store_path=store_path,
        generated_at=generated_at,
        kind=kind,
    )
    written = write_snapshots(out_dir, snapshots, manifest)
    total_rows = sum(len(rows) for rows in snapshots.values())
    print(
        f"Wrote {len(written)} files ({total_rows} rows across {len(snapshots)} views) "
        f"to {out_dir}"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
