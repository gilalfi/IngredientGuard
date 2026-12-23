# Scoring model

```
score = clamp( round_half_up( 100 + Σ component points ), 0, 100 )
```

Penalty components are ≤ 0, the whole-food bonus is ≥ 0. Each component is multiplied by the
strictness factor (penalties only) and then **capped**, so no single dimension can dominate.
All constants live at the top of `pipeline/ingredientguard/scoring.py`.

| Grade | Score |
|---|---|
| A | 80–100 |
| B | 65–79 |
| C | 50–64 |
| D | 35–49 |
| E | 0–34 |

## Estimated ingredient share (weights)

Labels list ingredients in descending order of weight. For each sibling list:

1. Declared percentages are used as-is (`oats (48%)` → 0.48).
2. The remaining mass is spread over undeclared items with a geometric decay of 0.7 by position.
3. Children of compound ingredients split their parent's share the same way (percentages inside
   a compound are read as "% of the parent").

Neutral ingredients (`water`) receive weight but are excluded from processing averages and
bonuses, so a drink is not "less processed" just because water comes first.

## Components

| Key | Cap | Rule |
|---|---|---|
| `processing` | 40 | Σ over matched non-neutral leaves of `share × (NOVA − 1)/3 × 25`, plus 5 if any NOVA 4 marker. ×1.4 when `preferMinimallyProcessed`. |
| `additives` | 30 | Per distinct additive: low 1.5 · unrated 2.5 · moderate 4 · high 8. |
| `added_sugars` | 25 | Per distinct sugar: `4 + share × 60`; +6 if a sugar is the first ingredient; +4 for ≥ 3 distinct sugars ("sugar splitting"). Disabled when `flagAddedSugars = false`. |
| `fats` | 20 | Hydrogenated/trans fat 12 · palm oil 6 · refined oil 1.5 (per distinct entry). |
| `sugar_fat_load` | 25 | Combined share *S* of added sugars + palm/refined/hydrogenated fats in the non-neutral composition. If *S* > 0.40: `(S − 0.40) / 0.60 × 30`, split across the contributing ingredients by share. Sugars are excluded when `flagAddedSugars = false`. |
| `nutrient_flags` | 12 | Refined grain `share × 12`; sodium source 2 (+3 if in the top 3 ingredients). |
| `dairy` | 30 | 10 per distinct dairy entry; only with `dairyFreeFocus`. |
| `uncertainty` | 15 | Per `UNMATCHED` item `1.5 + share × 15`. Unknown items are neither assumed safe nor harmful. |
| `whole_foods` (bonus) | 10 | Σ `share × 8` over NOVA 1 whole foods/grains; +2 if the first ingredient is one; +5 for ≤ 6 ingredients that are all matched, NOVA ≤ 2, include at least one whole food and have *S* ≤ 0.40. |

### Why a combined sugar + fat rule?

Each component is capped so no single dimension dominates. The side effect is that a *short* list made
mostly of sugar and palm oil was under-penalized: `sugar, palm oil, citric acid` scored **50 / C** because
the sugar component was already at its cap and nothing measured the two together. The joint-share rule
fixes this transparently. It now scores **34 / E** with a `sugar_fat_dominant` alert, and products whose
sugar/fat share stays below 40% are unaffected. The `+5` short-list bonus also no longer rewards lists like
`sugar, palm oil` (it requires a whole food and a low sugar/fat share).

## Alerts (badges)

`report.alerts` lists patterns a single number can hide. They are derived from the same deterministic
data, are already reflected in the score, and never change it:

| id | level | Raised when |
|---|---|---|
| `sugar_fat_dominant` | high | sugar + fat share *S* ≥ 0.50 ("Short list dominated by …" when ≤ 5 ingredients) |
| `trans_fat` | high | any ingredient flagged `trans_fat` |
| `high_concern_additives` | medium | any additive in the `high` concern tier |

The dashboard shows them as badges under the grade, and the CLI text format prints them under the score.

## Profile settings

| VS Code setting | CLI flag | Effect |
|---|---|---|
| `healthProfile.preferMinimallyProcessed` | `--[no-]prefer-minimally-processed` | Processing ×1.4 |
| `healthProfile.flagAddedSugars` | `--[no-]flag-added-sugars` | Enables `added_sugars` + sugar diagnostics |
| `healthProfile.dairyFreeFocus` | `--[no-]dairy-free-focus` | Enables `dairy` + dairy diagnostics |
| `healthProfile.strictness` | `--strictness` | relaxed ×0.8 · balanced ×1.0 · strict ×1.25 on penalties |
| `matchThreshold` | `--threshold` | Minimum similarity for `FUZZY` matches (0.5–1.0, default 0.86) |

## Invariants covered by tests

* Same input + dataset + profile ⇒ byte-identical report (`test_determinism_*`, `engine.test.ts`).
* `score == clamp(round(100 + Σ points))` for every sample product.
* Every reason's `path` refers to a row in `ingredients`.
* Strictness is monotonic (relaxed ≥ balanced ≥ strict); toggles move scores in the expected direction.
* Caps hold even for pathological inputs (e.g. a dozen high-concern additives).
* `sugar, palm oil, citric acid` grades D or E and raises `sugar_fat_dominant`; `oats, honey, butter` raises nothing.
* English results are byte-identical with `locale=auto` and `locale=en` (the language hook is inert for English).
* The LLM layer never changes `score`, `grade`, `breakdown`, `ingredients` or `summary`.

## Calibration and caveats

The constants were tuned so the sample catalog ranks as a nutrition-literate reader would
expect (whole-food products A, typical ultra-processed snacks D–E). They are **editorial
heuristics**, not a validated nutrient-profiling model such as Nutri-Score, and the score is
ingredient-based only: it does not read nutrition-facts tables (sugar g/100 g, salt, energy).
Treat it as an explainable screening signal, not medical or dietary advice.
