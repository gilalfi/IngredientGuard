"""Compare lookup latency: DatasetStore (JSON/SQLite in-memory) vs
PostgresStore (batched exact + pg_trgm fuzzy via GIN index).

Synthesises a workload of N aliases (default 100,000) by replicating
the sample dataset and perturbing names so the trgm index has something
to chew on. Runs three phases against each backend:

    1. load  — time to construct the store (Python-side build or
                 Postgres `SELECT * FROM dim_ingredient`).
    2. exact — resolve_alias / batch_exact over a shuffled lookup set.
    3. fuzzy — fuzzy_candidates against misspelt queries.

The DatasetStore path is always run. The PostgresStore path is skipped
unless `--dsn` is provided *and* `psycopg` is importable — the benchmark
is useful on its own as a baseline and does not require a running DB.

Usage::

    PYTHONPATH=pipeline python tools/benchmark_stores.py --n 100000
    PYTHONPATH=pipeline python tools/benchmark_stores.py --n 100000 \\
        --dsn "host=localhost user=ig password=... dbname=ig"
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
import sys
import time
from pathlib import Path
from typing import Callable

from ingredientguard.store import DatasetStore, Entry, merge_stores  # noqa: F401 — merge_stores not used but imported for parity

REPO_ROOT = Path(__file__).resolve().parents[1]
SAMPLES = REPO_ROOT / "data" / "samples"


# --------------------------------------------------------------- synth


def _synth_entries(target: int, source: DatasetStore) -> list[Entry]:
    """Replicate the source dataset until we have >= target entries.

    Each clone perturbs the name + id so the trgm index has distinct
    rows and the fuzzy query space is varied.
    """
    cloned: list[Entry] = []
    base = list(source.entries.values())
    i = 0
    while len(cloned) < target:
        template = base[i % len(base)]
        suffix = f"-{i:05d}"
        cloned.append(
            Entry(
                type=template.type,
                id=template.id + suffix,
                name=template.name + suffix,
                category=template.category,
                nova=template.nova,
                flags=template.flags,
                synonyms=tuple(s + suffix for s in template.synonyms),
                risk=template.risk,
                function=template.function,
                source="synthetic",
            )
        )
        i += 1
    return cloned[:target]


def _ingredients_from_entries(entries: list[Entry]) -> list[dict]:
    return [e.to_record() for e in entries if e.type == "ingredient"]


def _additives_from_entries(entries: list[Entry]) -> list[dict]:
    return [e.to_record() for e in entries if e.type == "additive"]


def _build_dataset_store(n: int) -> tuple[DatasetStore, float]:
    base = DatasetStore.load(SAMPLES)
    synth = _synth_entries(n, base)
    start = time.perf_counter()
    store = DatasetStore.from_records(
        _ingredients_from_entries(synth),
        _additives_from_entries(synth),
        meta={"version": f"synthetic-{n}"},
    )
    elapsed = time.perf_counter() - start
    return store, elapsed


# --------------------------------------------------------------- timers


def _time(fn: Callable[[], None], repeats: int = 3) -> dict:
    """Run `fn` `repeats` times and return mean / p95 (ms)."""
    samples: list[float] = []
    for _ in range(repeats):
        start = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - start) * 1000.0)
    return {
        "mean_ms": round(statistics.mean(samples), 2),
        "p95_ms": round(sorted(samples)[max(0, int(len(samples) * 0.95) - 1)], 2),
        "repeats": repeats,
    }


# --------------------------------------------------------------- backends


def _bench_dataset_store(n: int, lookup_count: int) -> dict:
    print(f"\n--- DatasetStore (n={n}) ---", flush=True)
    load_start = time.perf_counter()
    store, build_ms = _build_dataset_store(n)
    total_load_ms = round((time.perf_counter() - load_start) * 1000.0, 2)
    print(f"  load  : {total_load_ms:>8} ms (build {build_ms * 1000:.0f} ms)")

    rng = random.Random(42)
    aliases = list(store.aliases)
    lookup = rng.sample(aliases, k=min(lookup_count, len(aliases)))
    exact = _time(lambda: [store.resolve_alias(a) for a in lookup])
    print(f"  exact : {exact['mean_ms']:>8} ms mean (p95 {exact['p95_ms']} ms), n={len(lookup)}")

    needle = aliases[rng.randrange(len(aliases))][:6] + "x"  # perturbed
    import difflib
    fuzzy = _time(
        lambda: difflib.get_close_matches(needle, store.fuzzy_names, n=5, cutoff=0.6)
    )
    print(f"  fuzzy : {fuzzy['mean_ms']:>8} ms mean (p95 {fuzzy['p95_ms']} ms)")
    return {"backend": "DatasetStore", "n": n, "load_ms": total_load_ms, "exact": exact, "fuzzy": fuzzy}


def _bench_postgres_store(dsn: str, lookup_count: int) -> dict:
    print("\n--- PostgresStore ---", flush=True)
    try:
        import psycopg  # type: ignore[import-not-found]  # noqa: F401
    except ImportError:
        print("  skipped: psycopg not installed")
        return {"backend": "PostgresStore", "skipped": "psycopg not installed"}
    from ingredientguard.postgres_store import PostgresStore

    load_start = time.perf_counter()
    store = PostgresStore.load(dsn)
    total_load_ms = round((time.perf_counter() - load_start) * 1000.0, 2)
    print(f"  load  : {total_load_ms:>8} ms, {store.counts()}")

    rng = random.Random(42)
    aliases = list(store.aliases)
    lookup = rng.sample(aliases, k=min(lookup_count, len(aliases)))
    exact = _time(lambda: store.batch_exact(lookup))
    print(f"  exact : {exact['mean_ms']:>8} ms mean (p95 {exact['p95_ms']} ms), n={len(lookup)}")

    needle = aliases[rng.randrange(len(aliases))][:6] + "x"
    fuzzy = _time(lambda: store.fuzzy_candidates(needle, limit=5))
    print(f"  fuzzy : {fuzzy['mean_ms']:>8} ms mean (p95 {fuzzy['p95_ms']} ms)")
    return {"backend": "PostgresStore", "load_ms": total_load_ms, "exact": exact, "fuzzy": fuzzy}


# --------------------------------------------------------------- CLI


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Benchmark DatasetStore vs PostgresStore.")
    parser.add_argument("--n", type=int, default=100_000, help="Synthetic alias count for DatasetStore.")
    parser.add_argument(
        "--lookup-count",
        type=int,
        default=1_000,
        help="How many aliases to probe per exact-lookup pass.",
    )
    parser.add_argument(
        "--dsn",
        default="",
        help="Postgres DSN; omit to skip the PostgresStore branch.",
    )
    parser.add_argument(
        "--out",
        default="",
        help="Optional JSON path to write the raw timings to.",
    )
    args = parser.parse_args(argv)

    results = []
    results.append(_bench_dataset_store(args.n, args.lookup_count))
    if args.dsn:
        results.append(_bench_postgres_store(args.dsn, args.lookup_count))
    else:
        print("\n(skip PostgresStore: pass --dsn to include it)")

    if args.out:
        Path(args.out).write_text(json.dumps(results, indent=2), encoding="utf-8")
        print(f"\nwrote {args.out}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
