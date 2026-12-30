# IngredientGuard benchmark corpus

A labelled, repeatable test for the deterministic engine. `eval/fixtures/products.json`
is a hand-curated set of Israeli and bilingual packaged-food labels; each entry
declares what `ingredientguard.analyze_text` should produce (acceptable grade bucket,
NOVA ceiling, added-sugar / palm-oil presence, Hebrew prefix-ו splitting notes) and,
where relevant, the Israel MoH 2026 red-sticker labels implied by its per-100 g
nutriments.

## Run

```bash
PYTHONPATH=pipeline python -m eval.runner                       # text summary (exit 1 on any failure)
PYTHONPATH=pipeline python -m eval.runner --format markdown     # artifact-ready report
PYTHONPATH=pipeline python -m eval.runner --format json --out eval/last.json
PYTHONPATH=pipeline python -m eval.runner --fail-under 0.98     # loosen the gate (CI only)
```

The runner imports only `ingredientguard`, so it inherits the engine's stdlib-only
runtime. The Israel MoH threshold table is duplicated in `eval/runner.py` to preserve
the `pipeline/ → web/` import-boundary enforced by `tools/import_graph_check.py`;
`tests/python/test_eval_runner.py` asserts the duplicate stays byte-identical to
`web/api/app/analyze.py::MOH_THRESHOLDS`.

## Fixture schema

```jsonc
{
  "id": "he-020-nutella-he",                       // unique, stable, used in failure reports
  "lang": "en" | "he" | "mixed",                   // label-text language
  "category": "spread",                             // free-form, used only in aggregate buckets
  "description": "Hebrew hazelnut-cocoa spread",    // free-form, rendered in failure reports
  "ingredients": "רכיבים: סוכר, שמן דקלים, ...",     // the label text itself
  "nutriments": { "sugars_100g": 35.0, ... },      // optional; triggers MoH-label checks
  "profile": { "strictness": "strict" },           // optional; forwarded to HealthProfile.from_dict
  "expected": {
    // Any subset of these — missing keys are not checked.
    "grade_in": ["D", "E"],
    "score_gte": 50, "score_lte": 90,
    "nova_max_lte": 4, "nova_estimate_eq": 4,
    "has_added_sugar": true, "has_palm_oil": true,
    "flags_contain": ["palm_oil", "added_sugar"],
    "min_coverage": 0.95, "max_unmatched": 0, "min_matched": 2,
    "conjunction_split": true,                      // Hebrew prefix-ו splitting signal
    "moh_labels_contain": ["sugar", "salt", "saturated_fat"],
    "moh_labels_empty": true,                       // nutriments present but nothing crosses
    "moh_labels_none": true                         // no usable nutriment values
  }
}
```

A fixture fails if *any* expectation it declares fails. The report groups failures
by grade, language and category.
