"""Tests for the Sprint 4 benchmark runner (eval/runner.py).

Covers the three things the runner must not silently break:
  * every shipped fixture passes against the deterministic engine, so the
    corpus is a true regression signal rather than a soft-pass dashboard;
  * the MoH threshold table stays byte-identical to the one in
    ``web/api/app/analyze.py`` (the runner duplicates it to preserve the
    pipeline-does-not-import-web boundary enforced by
    ``tools/import_graph_check.py``);
  * the small pure helpers (loader, check builder, renderers, CLI gate)
    behave as the runner's contract promises.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
# The runner module and web.api.app.analyze both live outside the
# pytest `pythonpath` ("pipeline web/api"). Add the repo root so
# `eval.runner` imports cleanly without turning eval/ into a package
# dependency of the pipeline.
sys.path.insert(0, str(ROOT))

from eval import runner as eval_runner  # noqa: E402
from eval.runner import (  # noqa: E402
    DEFAULT_FIXTURES,
    Fixture,
    MOH_THRESHOLDS,
    _build_parser,
    _check,
    aggregate,
    compute_moh_labels,
    evaluate_all,
    evaluate_fixture,
    load_fixtures,
    render_json,
    render_markdown,
    render_text,
    run,
)


# ---------------- MoH threshold parity ----------------


def test_moh_thresholds_match_web_api():
    """The runner mirrors the thresholds from web/api/app/analyze.py.
    If the public API shifts a threshold, the runner (and the eval
    corpus) must shift with it — otherwise the benchmark drifts away
    from what the product actually ships to users."""
    from app.analyze import MOH_THRESHOLDS as API_THRESHOLDS

    assert MOH_THRESHOLDS == API_THRESHOLDS


def test_compute_moh_labels_matches_api_helper():
    """The runner's ``compute_moh_labels`` must agree with the private
    ``_compute_moh_labels`` in the API for every supported input shape,
    since both feed the same ``moh_labels`` field on the response."""
    from app.analyze import _compute_moh_labels

    cases = [
        None,
        {},
        {"sugars_100g": 30.0},
        {"sugars_100g": 22.5, "salt_100g": 1.5, "saturated-fat_100g": 5.0},
        {"sugars_100g": 1.0, "salt_100g": 0.1, "saturated-fat_100g": 0.1},
        {"sugars_100g": "n/a", "salt_100g": None, "saturated-fat_100g": "?"},
        {"energy-kcal_100g": 380},
        {"sugars_100g": 22.49},  # just below the boundary
    ]
    for nutriments in cases:
        assert compute_moh_labels(nutriments) == _compute_moh_labels(nutriments)


@pytest.mark.parametrize(
    "nutriments, expected",
    [
        (None, None),
        ({}, None),
        ({"sugars_100g": 30.0}, [{"nutrient": "sugar", "threshold_g_100": 22.5, "value_g_100": 30.0}]),
        ({"sugars_100g": 22.5}, [{"nutrient": "sugar", "threshold_g_100": 22.5, "value_g_100": 22.5}]),  # inclusive
        ({"sugars_100g": 22.49}, []),
        ({"salt_100g": "bad"}, None),  # no usable numeric field
        ({"sugars_100g": 1.0, "salt_100g": 0.1}, []),
    ],
)
def test_compute_moh_labels_boundaries(nutriments, expected):
    assert compute_moh_labels(nutriments) == expected


# ---------------- fixture loader ----------------


def test_loads_shipped_fixtures_cleanly():
    fixtures = load_fixtures(DEFAULT_FIXTURES)
    assert len(fixtures) >= 100, "Sprint-4 brief: ship ~100 fixtures or more"
    ids = [f.id for f in fixtures]
    assert len(ids) == len(set(ids)), "fixture ids must be unique"
    assert all(f.lang in {"en", "he", "mixed"} for f in fixtures)


def test_shipped_corpus_covers_the_required_dimensions():
    """The brief asks for grades, NOVA groups, added sugars, Hebrew
    conjunction ו splitting, and MoH red-label coverage. A benchmark
    that drops any of these loses the regression signal it was built
    for, so assert the corpus-shape invariants explicitly."""
    fixtures = load_fixtures(DEFAULT_FIXTURES)

    langs = {f.lang for f in fixtures}
    assert langs == {"en", "he", "mixed"}

    conj_split_fixtures = [f for f in fixtures if "conjunction_split" in f.expected]
    assert any(
        f.expected.get("conjunction_split") is True and f.lang == "he"
        for f in conj_split_fixtures
    ), "need at least one Hebrew ו-prefix splitting case"
    assert any(
        f.expected.get("conjunction_split") is False for f in conj_split_fixtures
    ), "need at least one 'must not split' control case"

    moh_fixtures = [f for f in fixtures if f.nutriments is not None]
    assert len(moh_fixtures) >= 10, "need a meaningful MoH-threshold slice"
    kinds = set()
    for f in moh_fixtures:
        for k in ("moh_labels_contain", "moh_labels_empty", "moh_labels_none"):
            if k in f.expected:
                kinds.add(k)
    assert kinds == {"moh_labels_contain", "moh_labels_empty", "moh_labels_none"}


def test_loader_rejects_duplicate_ids(tmp_path):
    bad = tmp_path / "dup.json"
    bad.write_text(
        json.dumps(
            [
                {"id": "x", "lang": "en", "ingredients": "oats", "expected": {}},
                {"id": "x", "lang": "en", "ingredients": "water", "expected": {}},
            ]
        ),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="duplicate id"):
        load_fixtures(bad)


def test_loader_rejects_unknown_lang(tmp_path):
    bad = tmp_path / "lang.json"
    bad.write_text(
        json.dumps([{"id": "a", "lang": "fr", "ingredients": "sucre", "expected": {}}]),
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="lang must be"):
        load_fixtures(bad)


def test_loader_rejects_missing_keys(tmp_path):
    bad = tmp_path / "missing.json"
    bad.write_text(json.dumps([{"id": "a", "lang": "en"}]), encoding="utf-8")
    with pytest.raises(ValueError, match="missing key"):
        load_fixtures(bad)


def test_loader_rejects_non_array(tmp_path):
    bad = tmp_path / "shape.json"
    bad.write_text(json.dumps({"id": "a"}), encoding="utf-8")
    with pytest.raises(ValueError, match="expected a JSON array"):
        load_fixtures(bad)


# ---------------- evaluation ----------------


def test_full_corpus_passes_against_engine(store):
    """Every shipped fixture must pass. This is the regression line —
    if a scoring, matcher or locale change moves a labelled product
    across a bucket, we want it to show up here first, before shipping."""
    fixtures = load_fixtures(DEFAULT_FIXTURES)
    results = evaluate_all(fixtures, store)
    failures = [r for r in results if not r.passed]
    assert not failures, "failed fixtures: " + ", ".join(
        f"{r.id} ({[c['name'] for c in r.failed_checks]})" for r in failures[:5]
    )


def test_fixture_evaluation_detects_a_wrong_expectation(store):
    """A fixture whose expectation is intentionally wrong should fail —
    the runner must not quietly green-light anything."""
    bogus = Fixture(
        id="bogus",
        lang="en",
        ingredients="Rolled oats, salt",
        expected={"grade_in": ["E"]},  # plain oats are not E
    )
    r = evaluate_fixture(bogus, store)
    assert r.passed is False
    assert r.failed_checks and r.failed_checks[0]["name"] == "grade_in"


def test_fixture_with_invalid_input_text_is_reported_as_error(store):
    """Empty ingredients raise InputError inside the engine; the runner
    should capture the error rather than crash the whole run."""
    broken = Fixture(id="empty", lang="en", ingredients="   ", expected={"grade_in": ["A"]})
    r = evaluate_fixture(broken, store)
    assert r.passed is False
    assert r.error is not None and "InputError" in r.error


def test_check_helper_shape():
    row = _check("label", False, "expected", "actual")
    assert row == {"name": "label", "passed": False, "expected": "expected", "actual": "actual"}


# ---------------- aggregation + rendering ----------------


def test_aggregate_shape(store):
    fixtures = load_fixtures(DEFAULT_FIXTURES)[:10]
    agg = aggregate(evaluate_all(fixtures, store))
    assert set(agg) == {"total", "passed", "failed", "pass_rate", "by_grade", "by_lang", "by_category", "failures"}
    assert agg["total"] == 10
    assert agg["passed"] + agg["failed"] == 10
    assert 0.0 <= agg["pass_rate"] <= 1.0


def test_text_render_contains_summary_line():
    agg = {"total": 3, "passed": 3, "failed": 0, "pass_rate": 1.0,
           "by_grade": {"A": {"total": 3, "passed": 3}}, "by_lang": {"en": {"total": 3, "passed": 3}},
           "by_category": {}, "failures": []}
    out = render_text(agg)
    assert "Fixtures: 3" in out
    assert "100.0%" in out
    assert "A 3/3" in out


def test_json_render_is_valid_json():
    agg = {"total": 1, "passed": 1, "failed": 0, "pass_rate": 1.0,
           "by_grade": {}, "by_lang": {}, "by_category": {}, "failures": []}
    out = render_json(agg)
    assert json.loads(out) == agg


def test_markdown_render_lists_failures():
    agg = {
        "total": 1, "passed": 0, "failed": 1, "pass_rate": 0.0,
        "by_grade": {}, "by_lang": {}, "by_category": {},
        "failures": [{
            "id": "bad-1", "description": "demo",
            "checks": [{"name": "grade_in", "passed": False, "expected": ["A"], "actual": "E"}],
            "error": None,
        }],
    }
    out = render_markdown(agg)
    assert "## Failures" in out
    assert "**bad-1**" in out
    assert "grade_in" in out


def test_markdown_render_no_failures_note():
    agg = {"total": 1, "passed": 1, "failed": 0, "pass_rate": 1.0,
           "by_grade": {"A": {"total": 1, "passed": 1}}, "by_lang": {"en": {"total": 1, "passed": 1}},
           "by_category": {}, "failures": []}
    out = render_markdown(agg)
    assert "_No failures._" in out


# ---------------- CLI gate ----------------


def test_cli_exits_zero_when_pass_rate_meets_threshold(tmp_path):
    out_file = tmp_path / "report.json"
    parser = _build_parser()
    args = parser.parse_args(["--fail-under", "1.0", "--format", "json", "--out", str(out_file)])
    assert run(args) == 0
    payload = json.loads(out_file.read_text(encoding="utf-8"))
    assert payload["pass_rate"] == 1.0
    assert payload["total"] >= 100


def test_cli_exits_one_with_impossible_fail_under(tmp_path, monkeypatch):
    """Pin a pass_rate below the gate by patching ``aggregate`` to force
    a failure; proves the exit-code contract works both directions."""
    out_file = tmp_path / "report.json"
    original = eval_runner.aggregate

    def stub(results):
        agg = original(results)
        agg["pass_rate"] = 0.5
        return agg

    monkeypatch.setattr(eval_runner, "aggregate", stub)
    parser = _build_parser()
    args = parser.parse_args(["--fail-under", "0.9", "--format", "json", "--out", str(out_file)])
    assert run(args) == 1
