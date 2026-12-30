"""Benchmark runner for IngredientGuard.

Each fixture in ``eval/fixtures/products.json`` declares what the
engine should produce for a given label: the acceptable grade bucket,
a NOVA ceiling, added-sugar / palm-oil presence, Hebrew prefix-``ו``
conjunction notes, and optionally the Israel MoH 2026 red-sticker
labels implied by per-100g/100mL nutriments. The runner analyses each
fixture with :func:`ingredientguard.analyze_text` and reports pass /
fail per check plus roll-ups by grade, language and NOVA tier.

The runner imports from ``ingredientguard`` only, so it inherits the
stdlib-only runtime guarantee of the engine. MoH thresholds are
duplicated here (not imported from ``web/api``) so the pipeline ↔ web
import boundary is preserved; ``tests/python/test_eval_runner.py``
asserts the two constants stay in sync.

Usage::

    python -m eval.runner                       # text output, all must pass
    python -m eval.runner --format json         # machine-readable
    python -m eval.runner --format markdown     # doc artifact
    python -m eval.runner --fail-under 0.95     # exit 1 if pass-rate < 95%
    python -m eval.runner --out report.json     # save to file
    python -m eval.runner --fixtures path.json  # custom corpus
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

from ingredientguard.analyze import AnalysisOptions, analyze_text
from ingredientguard.scoring import HealthProfile
from ingredientguard.store import DatasetStore

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_FIXTURES = Path(__file__).resolve().parent / "fixtures" / "products.json"
DEFAULT_DATASET = ROOT / "data" / "samples"

# Israel MoH 2026 red-sticker thresholds per 100 g / 100 mL. Kept in
# sync with web/api/app/analyze.py::MOH_THRESHOLDS — the sync is
# asserted by tests/python/test_eval_runner.py so pipeline stays free
# of a web import.
MOH_THRESHOLDS: dict[str, tuple[str, float]] = {
    "sugar": ("sugars_100g", 22.5),
    "salt": ("salt_100g", 1.5),
    "saturated_fat": ("saturated-fat_100g", 5.0),
}


# ---------- fixtures ----------


@dataclass(frozen=True)
class Fixture:
    id: str
    lang: str
    ingredients: str
    expected: dict[str, Any]
    category: str = ""
    description: str = ""
    nutriments: dict[str, Any] | None = None
    profile: dict[str, Any] | None = None


def load_fixtures(path: Path) -> list[Fixture]:
    """Parse the fixture JSON and validate every entry has the keys
    the runner depends on. Validation is strict — malformed fixtures
    should fail loudly, not silently pass."""
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError(f"{path}: expected a JSON array of fixtures")
    seen: set[str] = set()
    fixtures: list[Fixture] = []
    for i, entry in enumerate(raw):
        if not isinstance(entry, dict):
            raise ValueError(f"{path}#{i}: not an object")
        for key in ("id", "lang", "ingredients", "expected"):
            if key not in entry:
                raise ValueError(f"{path}#{i}: missing key '{key}'")
        if entry["id"] in seen:
            raise ValueError(f"{path}#{i}: duplicate id '{entry['id']}'")
        seen.add(entry["id"])
        if entry["lang"] not in ("en", "he", "mixed"):
            raise ValueError(f"{path}#{entry['id']}: lang must be en/he/mixed")
        fixtures.append(
            Fixture(
                id=entry["id"],
                lang=entry["lang"],
                ingredients=entry["ingredients"],
                expected=entry["expected"],
                category=entry.get("category", ""),
                description=entry.get("description", ""),
                nutriments=entry.get("nutriments"),
                profile=entry.get("profile"),
            )
        )
    return fixtures


# ---------- MoH helper (pure, mirrors web/api) ----------


def compute_moh_labels(nutriments: dict | None) -> list[dict] | None:
    """Return a list of crossed MoH thresholds, ``[]`` if nutriments
    are present but clean, or ``None`` if no usable values were found.
    Byte-identical to ``web/api/app/analyze.py::_compute_moh_labels``."""
    if not isinstance(nutriments, dict):
        return None
    labels: list[dict] = []
    has_any = False
    for nutrient, (key, threshold) in MOH_THRESHOLDS.items():
        raw = nutriments.get(key)
        if raw is None:
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        has_any = True
        if value >= threshold:
            labels.append(
                {"nutrient": nutrient, "threshold_g_100": threshold, "value_g_100": value}
            )
    if not has_any:
        return None
    return labels


# ---------- evaluation ----------


@dataclass
class EvalResult:
    id: str
    lang: str
    category: str
    description: str
    passed: bool
    checks: list[dict] = field(default_factory=list)
    actual: dict[str, Any] = field(default_factory=dict)
    error: str | None = None

    @property
    def failed_checks(self) -> list[dict]:
        return [c for c in self.checks if not c["passed"]]

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "lang": self.lang,
            "category": self.category,
            "description": self.description,
            "passed": self.passed,
            "actual": self.actual,
            "checks": self.checks,
            "error": self.error,
        }


def _check(label: str, passed: bool, expected: Any, actual: Any) -> dict:
    return {"name": label, "passed": bool(passed), "expected": expected, "actual": actual}


def evaluate_fixture(fixture: Fixture, store: DatasetStore) -> EvalResult:
    """Run one fixture end-to-end and compare every declared
    expectation against the engine output."""
    profile = HealthProfile.from_dict(fixture.profile or {})
    options = AnalysisOptions.for_dataset(DEFAULT_DATASET, profile=profile)
    result = EvalResult(
        id=fixture.id, lang=fixture.lang, category=fixture.category,
        description=fixture.description, passed=False,
    )
    try:
        report = analyze_text(fixture.ingredients, store, options)
    except Exception as exc:  # pragma: no cover — surface loudly
        result.error = f"{type(exc).__name__}: {exc}"
        return result

    summary = report["summary"]
    actual = {
        "grade": report["grade"],
        "score": report["score"],
        "nova_estimate": summary.get("nova_estimate"),
        "coverage": summary["coverage"],
        "unmatched": summary["unmatched"],
        "added_sugar_sources": summary["added_sugar_sources"],
        "flags": list(summary["flags"]),
        "notes": list(report.get("notes", [])),
    }
    exp = fixture.expected

    if "grade_in" in exp:
        grades = exp["grade_in"]
        result.checks.append(
            _check("grade_in", report["grade"] in grades, grades, report["grade"])
        )
    if "score_gte" in exp:
        result.checks.append(
            _check("score_gte", report["score"] >= exp["score_gte"], exp["score_gte"], report["score"])
        )
    if "score_lte" in exp:
        result.checks.append(
            _check("score_lte", report["score"] <= exp["score_lte"], exp["score_lte"], report["score"])
        )
    if "nova_max_lte" in exp:
        nova = summary.get("nova_estimate")
        ok = nova is None or nova <= exp["nova_max_lte"]
        result.checks.append(_check("nova_max_lte", ok, exp["nova_max_lte"], nova))
    if "nova_estimate_eq" in exp:
        nova = summary.get("nova_estimate")
        result.checks.append(
            _check("nova_estimate_eq", nova == exp["nova_estimate_eq"], exp["nova_estimate_eq"], nova)
        )
    if "has_added_sugar" in exp:
        has = summary["added_sugar_sources"] > 0
        result.checks.append(
            _check("has_added_sugar", has == exp["has_added_sugar"], exp["has_added_sugar"], has)
        )
    if "has_palm_oil" in exp:
        has = "palm_oil" in summary["flags"]
        result.checks.append(
            _check("has_palm_oil", has == exp["has_palm_oil"], exp["has_palm_oil"], has)
        )
    if "flags_contain" in exp:
        required = set(exp["flags_contain"])
        missing = sorted(required - set(summary["flags"]))
        result.checks.append(
            _check("flags_contain", not missing, exp["flags_contain"], summary["flags"])
        )
    if "min_coverage" in exp:
        ok = summary["coverage"] >= exp["min_coverage"]
        result.checks.append(_check("min_coverage", ok, exp["min_coverage"], summary["coverage"]))
    if "max_unmatched" in exp:
        ok = summary["unmatched"] <= exp["max_unmatched"]
        result.checks.append(_check("max_unmatched", ok, exp["max_unmatched"], summary["unmatched"]))
    if "conjunction_split" in exp:
        # Pass if *some* leaf was split on a conjunction.
        split_paths = [row["path"] for row in report["ingredients"] if row.get("conjunction")]
        ok = (len(split_paths) > 0) == bool(exp["conjunction_split"])
        result.checks.append(
            _check("conjunction_split", ok, exp["conjunction_split"], bool(split_paths))
        )
    if "min_matched" in exp:
        matched = summary["matched"] + summary["fuzzy"]
        ok = matched >= exp["min_matched"]
        result.checks.append(_check("min_matched", ok, exp["min_matched"], matched))

    if fixture.nutriments is not None:
        labels = compute_moh_labels(fixture.nutriments)
        actual["moh_labels"] = labels
        if "moh_labels_contain" in exp:
            want = set(exp["moh_labels_contain"])
            got = {lbl["nutrient"] for lbl in (labels or [])}
            missing = sorted(want - got)
            result.checks.append(
                _check("moh_labels_contain", not missing, exp["moh_labels_contain"], sorted(got))
            )
        if "moh_labels_empty" in exp:
            is_empty = labels == []
            ok = is_empty == bool(exp["moh_labels_empty"])
            result.checks.append(
                _check("moh_labels_empty", ok, exp["moh_labels_empty"], is_empty)
            )
        if "moh_labels_none" in exp:
            is_none = labels is None
            ok = is_none == bool(exp["moh_labels_none"])
            result.checks.append(_check("moh_labels_none", ok, exp["moh_labels_none"], is_none))

    result.actual = actual
    result.passed = not result.failed_checks and result.error is None
    return result


def evaluate_all(fixtures: Iterable[Fixture], store: DatasetStore) -> list[EvalResult]:
    return [evaluate_fixture(f, store) for f in fixtures]


# ---------- aggregation + reporting ----------


def _bucket(results: list[EvalResult], key) -> dict[str, dict]:
    """Group by the given keyfn; keep deterministic ordering."""
    buckets: dict[str, dict] = {}
    for r in results:
        k = str(key(r))
        b = buckets.setdefault(k, {"total": 0, "passed": 0})
        b["total"] += 1
        if r.passed:
            b["passed"] += 1
    return dict(sorted(buckets.items()))


def aggregate(results: list[EvalResult]) -> dict:
    total = len(results)
    passed = sum(1 for r in results if r.passed)
    by_grade = _bucket(results, lambda r: r.actual.get("grade", "?"))
    by_lang = _bucket(results, lambda r: r.lang)
    by_cat = _bucket(results, lambda r: r.category or "uncategorised")
    failures = [r.to_dict() for r in results if not r.passed]
    return {
        "total": total,
        "passed": passed,
        "failed": total - passed,
        "pass_rate": round(passed / total, 4) if total else 0.0,
        "by_grade": by_grade,
        "by_lang": by_lang,
        "by_category": by_cat,
        "failures": failures,
    }


def render_text(agg: dict) -> str:
    lines = ["IngredientGuard eval", "====================",
             f"Fixtures: {agg['total']}   Pass: {agg['passed']} "
             f"({agg['pass_rate']*100:.1f}%)   Fail: {agg['failed']}"]
    if agg["by_grade"]:
        pieces = [f"{g} {b['passed']}/{b['total']}" for g, b in agg["by_grade"].items()]
        lines.append("By grade:  " + "   ".join(pieces))
    if agg["by_lang"]:
        pieces = [f"{l} {b['passed']}/{b['total']}" for l, b in agg["by_lang"].items()]
        lines.append("By lang:   " + "   ".join(pieces))
    if agg["failures"]:
        lines.append("")
        lines.append("Failures:")
        for f in agg["failures"]:
            if f.get("error"):
                lines.append(f"  * {f['id']}  error: {f['error']}")
                continue
            for c in f["checks"]:
                if c["passed"]:
                    continue
                lines.append(
                    f"  * {f['id']}  {c['name']}: expected={c['expected']!r}  actual={c['actual']!r}"
                )
    return "\n".join(lines) + "\n"


def render_json(agg: dict) -> str:
    return json.dumps(agg, indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def render_markdown(agg: dict) -> str:
    lines = ["# IngredientGuard benchmark report", ""]
    lines.append(
        f"**Fixtures:** {agg['total']}  **Pass:** {agg['passed']} "
        f"({agg['pass_rate']*100:.1f}%)  **Fail:** {agg['failed']}"
    )
    lines.append("")
    if agg["by_grade"]:
        lines.append("## By grade")
        lines.append("| grade | passed | total |")
        lines.append("|---|---:|---:|")
        for g, b in agg["by_grade"].items():
            lines.append(f"| {g} | {b['passed']} | {b['total']} |")
        lines.append("")
    if agg["by_lang"]:
        lines.append("## By language")
        lines.append("| lang | passed | total |")
        lines.append("|---|---:|---:|")
        for l, b in agg["by_lang"].items():
            lines.append(f"| {l} | {b['passed']} | {b['total']} |")
        lines.append("")
    if agg["failures"]:
        lines.append("## Failures")
        for f in agg["failures"]:
            lines.append(f"- **{f['id']}** — {f.get('description') or ''}")
            if f.get("error"):
                lines.append(f"  - error: `{f['error']}`")
                continue
            for c in f["checks"]:
                if c["passed"]:
                    continue
                lines.append(
                    f"  - `{c['name']}` expected `{c['expected']}`, got `{c['actual']}`"
                )
    else:
        lines.append("_No failures._")
    return "\n".join(lines) + "\n"


RENDERERS = {"text": render_text, "json": render_json, "markdown": render_markdown}


# ---------- CLI ----------


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m eval.runner", description=__doc__.splitlines()[0])
    p.add_argument("--fixtures", type=Path, default=DEFAULT_FIXTURES, help="path to the fixture JSON")
    p.add_argument("--dataset", type=Path, default=DEFAULT_DATASET, help="dataset directory")
    p.add_argument("--format", choices=sorted(RENDERERS), default="text", help="output format")
    p.add_argument("--out", type=Path, default=None, help="write the rendered report to this file")
    p.add_argument("--fail-under", type=float, default=1.0,
                   help="exit 1 if the pass rate is below this fraction (default: 1.0)")
    return p


def run(args: argparse.Namespace) -> int:
    fixtures = load_fixtures(args.fixtures)
    store = DatasetStore.load(args.dataset)
    results = evaluate_all(fixtures, store)
    agg = aggregate(results)
    rendered = RENDERERS[args.format](agg)
    if args.out is not None:
        args.out.write_text(rendered, encoding="utf-8")
    else:
        sys.stdout.write(rendered)
    return 0 if agg["pass_rate"] >= args.fail_under else 1


def main(argv: list[str] | None = None) -> int:
    return run(_build_parser().parse_args(argv))


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
