# Architecture

IngredientGuard is a hybrid system: **deterministic rules** decide the score, a **local dataset**
grounds every ingredient, and an **optional LLM** may only *explain* or *suggest*. These
responsibilities are split into four layers with one-way dependencies.

## Dataflow

```mermaid
flowchart LR
    subgraph Inputs
        A1[Selected text]
        A2[.ingredients file]
        A3["Product JSON<br/>(ingredients_text)"]
        A4[Markdown block]
        A5[Barcode]
    end

    subgraph EXT["VS Code extension (TypeScript)"]
        X1["input.ts<br/>locate text + offset map"]
        X2["engine.ts + cache.ts<br/>SHA-256 report cache → spawn python, JSON over stdio"]
        X3["report.ts<br/>webview dashboard"]
        X4["diagnostics.ts / hoverText.ts<br/>squiggles + hovers"]
    end

    subgraph PY["Python engine (pipeline/ingredientguard)"]
        P0["product_input.py<br/>JSON / Markdown / OFF barcode"]
        L1["Layer 1: parser.py + normalize.py<br/>tree, spans, %, E-numbers, synonyms"]
        L2["Layer 2: matcher.py<br/>exact → contextual → fuzzy → UNMATCHED"]
        DS[("store.py<br/>JSON dir / JSON / SQLite")]
        L3["Layer 3: scoring.py<br/>deterministic 0–100 + A–E"]
        ALT["alternatives.py<br/>tips + catalog"]
        L4["Layer 4: llm.py (optional)<br/>advisory explanation + suggestions"]
        R[["Report JSON<br/>(schema_version 1)"]]
    end

    A1 & A2 & A3 & A4 --> X1 --> X2
    A5 --> X2
    X2 -- request --> P0 --> L1 --> L2
    LOC["locales.py<br/>locale_tables/*.json"] -.-> L1 & L2
    DS --> L2
    L2 --> L3 --> ALT --> R
    L3 -. "read-only copy" .-> L4 -. "advisory fields only" .-> R
    R -- stdout --> X2
    X2 --> X3
    X2 --> X4
```

## Layer contracts

| Layer | Module | Input | Output | Must never |
|---|---|---|---|---|
| 1 Parser & normalizer | `parser.py`, `normalize.py` | raw label text | `ParsedIngredient` tree with `raw`, `start/end`, `percent`, `e_number`, `detail`, `role` | consult the dataset; lose the original text |
| 2 Matcher | `matcher.py`, `store.py` | leaf nodes + dataset | `MatchResult` (`MATCHED`/`FUZZY`/`UNMATCHED`, method, confidence, entry, candidates) | attach dataset attributes to an `UNMATCHED` item |
| 3 Scoring | `scoring.py` | matched leaves + `HealthProfile` | score, grade, capped components with per-ingredient reasons | use randomness, time, network or the LLM |
| 4 Verifier | `llm.py` | a *copy* of the summary + unmatched candidates | `llm` block: status, explanation, suggestions (`applied: false`) | modify score/grade/breakdown/matches; raise |

### Paired ingredients ("salt and pepper")

Splitting on "and" is a Layer 1 / Layer 2 collaboration so the parser stays dataset-free:

1. **Parser proposes.** A bracket-free segment containing ` and `, ` & ` or ` and/or ` becomes a
   `group` with `conjunction: true` and one child per part (spans preserved). It does **not** propose
   a split for functional class labels ("vitamins and minerals"), a curated list of compound names
   ("sweet and sour", "salt and vinegar", "live and active cultures", …), or chemical names where the
   left side is a prefix ("mono- and diglycerides"). Allergen statements are cut before splitting.
   A leading "and" after an Oxford comma is dropped.
2. **Matcher disposes.** `collapse_conjunctions` undoes a proposed split when the *whole* phrase is a
   dataset alias, so any multi-word name you add to the dataset is protected automatically.
3. A shared head noun is resolved through the existing parent-context variant:
   "palm and sunflower oil" → `palm` + parent's last word → **palm oil**, plus **sunflower oil**.

### Label languages (locale hook)

`locales.py` loads JSON tables from `ingredientguard/locale_tables/` (Hebrew ships as `he.json`). A table
maps local terms and class labels onto the English vocabulary the dataset already contains, and adds
label prefixes ("רכיבים:"), allergen-statement markers ("עלול להכיל"), qualifiers, conjunction words
and E-number prefixes. `auto` enables a table only when its `detect` regex (a Unicode script range)
matches the text, so English input never touches it. Locale terms become an extra matcher variant
(`method: "locale_synonym"`); scoring is unchanged. Hebrew's "and" is a prefix letter (ו) attached to the
next word, so the Hebrew table deliberately defines no conjunctions: naive prefix splitting would break
terms such as "חומרי טעם וריח" (flavorings). Dataset-guarded prefix splitting is future work.

### Report cache (extension)

The extension reuses reports for identical requests via a SHA-256 key over the request, the active
settings and file signatures of the dataset and engine. See [performance.md](performance.md) for
measurements and trade-offs.

The orchestrator (`analyze.py`) calls the layers in order and computes the LLM block **after** the
deterministic report is complete. Tests assert that the deterministic part of a report is
byte-identical with the LLM disabled, succeeding, timing out or returning garbage.

## Why a Python engine behind the extension?

* **Single source of truth.** The same code produces CLI output, CI test results and editor
  diagnostics, so the scoring rules are never duplicated in TypeScript.
* **Data tooling.** Dataset ingestion (OFF taxonomies, USDA CSVs, SQLite) is natural in Python.
* **Zero runtime dependencies.** The engine uses only the standard library (`sqlite3`, `difflib`,
  `urllib`, `json`), so "install Python 3.10+" is the only prerequisite.

The extension talks to the engine through a tiny protocol:
`python -m ingredientguard analyze --stdin-json`, a JSON request on stdin, a single JSON line on
stdout (`{"error": {...}}` on failure, with exit codes 2/3/4 for input/dataset/network errors).
Secrets (LLM API key) travel only via environment variables, never on the command line.

## Offsets end-to-end

Diagnostics and hovers need to point at the exact characters on the label:

1. `input.ts` finds the ingredient text in the document and records `baseOffset`. For JSON
   string literals with escapes (`è`, `\"`) it builds an `offsetMap` from decoded
   characters to source positions.
2. The parser records `[start, end)` for every node in **code points** (Python string indices).
3. `toDocumentOffset()` converts code points → UTF-16 units → document offsets.

## Determinism and auditability

* Fixed rule order; ties broken lexicographically; component points rounded half-up to 0.1.
* No timestamps in reports. `engine.fingerprint` = SHA-256 of (text, dataset fingerprint,
  threshold, profile, engine version), so two reports can be compared for provenance.
* `engine.dataset_version` embeds a content hash of the loaded dataset.
* Every penalty lists the ingredient `path` and raw label text that caused it.

## Error handling

| Situation | Behavior |
|---|---|
| Dataset path missing / malformed JSON / corrupt SQLite | `DatasetError` with file, line and remediation hint (exit 3) |
| Invalid records in a dataset | skipped and listed in `validate` warnings; loading continues |
| Empty input, statement-only text, oversized text, bad threshold | `InputError` (exit 2) |
| Unbalanced brackets | parsed tolerantly; warning added to the report |
| Barcode lookup offline / not found | `NetworkError` (exit 4) / `InputError` |
| LLM disabled, unreachable, timed out, malformed output, hallucinated ids | `llm.status` = `disabled` / `error` / `timeout` / `partial`; ids not in the candidate list are dropped |
| Python missing / Microsoft Store stub / wrong pipeline path | extension shows an actionable error with an "Open Settings" button |
| Engine hangs | killed after `ingredientGuard.engineTimeoutMs` |
