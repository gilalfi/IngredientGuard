"""Measure where engine time goes: process spawn vs. dataset load vs. analysis, at several dataset sizes.

    python tools/benchmark.py                      # sample dataset only
    python tools/benchmark.py --synthetic 20000,100000 --runs 5

Synthetic datasets are the sample dataset plus N generated ingredient entries (written to a temp dir).
The analyzed label contains one unknown ingredient so the fuzzy-matching path is exercised.
Results feed docs/performance.md.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

from ingredientguard.analyze import AnalysisOptions, analyze_text  # noqa: E402
from ingredientguard.store import DatasetStore  # noqa: E402

SAMPLES = ROOT / "data" / "samples"
TEXT = (
    "Enriched wheat flour (wheat flour, niacin, reduced iron, thiamine mononitrate, folic acid), sugar, palm oil, "
    "cocoa powder processed with alkali, high fructose corn syrup, leavening (baking soda, calcium phosphate), salt, "
    "soy lecithin, vanillin, zorbitol syrup."
)
WORDS = ["alpha", "beta", "gamma", "delta", "kale", "millet", "sorghum", "teff", "yuzu", "quince", "fennel", "lupin"]


def median_ms(fn, runs: int) -> float:
    samples = []
    for _ in range(runs):
        t = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t) * 1000)
    return round(statistics.median(samples), 1)


def synthetic_dataset(n: int, folder: Path) -> Path:
    data = json.loads((SAMPLES / "ingredients.json").read_text(encoding="utf-8"))
    for i in range(n):
        name = f"{WORDS[i % len(WORDS)]} {WORDS[(i // 7) % len(WORDS)]} extract {i:06d}"
        data["ingredients"].append({"id": f"syn:{i}", "name": name, "synonyms": [f"{name} powder"], "nova": 3, "category": "other"})
    data["additives"] = json.loads((SAMPLES / "additives.json").read_text(encoding="utf-8"))["additives"]
    out = folder / f"synthetic-{n}.json"
    out.write_text(json.dumps(data), encoding="utf-8")
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=7)
    ap.add_argument("--synthetic", default="", help="Comma-separated extra entry counts, e.g. 20000,100000")
    args = ap.parse_args()
    env = {**os.environ, "PYTHONPATH": str(ROOT / "pipeline")}

    rows = []
    rows.append(("Python interpreter start (`python -c pass`)", median_ms(
        lambda: subprocess.run([sys.executable, "-c", "pass"], check=True), args.runs)))
    rows.append(("Full CLI analysis, sample dataset (spawn + load + analyze)", median_ms(
        lambda: subprocess.run([sys.executable, "-m", "ingredientguard", "analyze", "--text", TEXT, "--dataset", str(SAMPLES)],
                               env=env, capture_output=True, check=True), args.runs)))
    rows.append(("Load sample dataset in-process", median_ms(lambda: DatasetStore.load(SAMPLES), args.runs)))
    store = DatasetStore.load(SAMPLES)
    rows.append(("Analyze in-process (dataset already loaded)", median_ms(lambda: analyze_text(TEXT, store, AnalysisOptions()), args.runs)))

    sizes = [int(s) for s in args.synthetic.split(",") if s.strip()]
    with tempfile.TemporaryDirectory() as tmp:
        for n in sizes:
            path = synthetic_dataset(n, Path(tmp))
            runs = max(1, min(args.runs, 3))
            rows.append((f"Load JSON dataset, +{n:,} entries", median_ms(lambda: DatasetStore.load(path), runs)))
            big = DatasetStore.load(path)
            db = big.write_sqlite(Path(tmp) / f"synthetic-{n}.sqlite")
            rows.append((f"Load SQLite dataset, +{n:,} entries", median_ms(lambda: DatasetStore.load(db), runs)))
            rows.append((f"Analyze in-process, +{n:,} entries (1 fuzzy lookup)", median_ms(
                lambda: analyze_text(TEXT, big, AnalysisOptions()), runs)))

    print(f"Machine: {platform.platform()}, Python {platform.python_version()}, median of {args.runs} runs\n")
    print("| Step | Median (ms) |\n|---|---|")
    for label, ms in rows:
        print(f"| {label} | {ms} |")
    return 0


if __name__ == "__main__":
    sys.exit(main())
