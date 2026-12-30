# IngredientGuard

**Explainable, dataset-grounded health scores for packaged-food ingredient lists, inside VS Code.**

Paste a label, open a product JSON, or point at a barcode. IngredientGuard parses every
ingredient, matches it against a local food & additive dataset, and returns a reproducible
**0–100 score with an A–E grade**, a per-ingredient breakdown, risk badges, and cleaner
alternatives. Every point it deducts is traceable to a specific word on the label.

<p align="center"><img src="docs/images/dashboard.png" alt="IngredientGuard dashboard for Choco Sandwich Cookies: grade E 32/100, score breakdown and ingredient table" width="820"></p>

```
Choco Sandwich Cookies (sample)            Score: 32/100   Grade: E

  Processing level (NOVA)    -21.5     Added sugars          -25.0
  Additives                  -10.0     Fat quality            -6.0
  Refined grains & sodium     -3.2     Sugar + fat dominance  -1.9

  Cleaner alternatives: Date & Almond Cookies (100, A) · Oat & Honey Biscuits (92, A)
```

## Why it's built this way

Ingredient scoring with an LLM alone is fluent but unverifiable: it invents matches, drifts
between runs and cannot show its work. IngredientGuard uses a **hybrid architecture** instead:

| Layer | Responsibility | Guarantee |
|---|---|---|
| **1 · Parser & normalizer** | Nested parentheses, percentages, E-numbers/INS codes, "A and B" pairs, synonyms, casing, allergen statements; pluggable label languages | Original text and character offsets preserved for audit |
| **2 · Dataset matcher** | Exact → contextual → locale → fuzzy matching against a local SQLite/JSON store; NOVA-style tiers and additive flags | Unknown items are marked **`UNMATCHED`**, never guessed |
| **3 · Scoring engine** | Capped, weighted components plus a combined sugar + fat rule, modulated by your health profile; alert badges | Deterministic: same input, same bytes, with a SHA-256 fingerprint |
| **4 · LLM verifier** *(optional)* | Short explanation; mapping *suggestions* for `UNMATCHED` items via Ollama or any OpenAI-compatible API | Advisory only; it **cannot** change the score, and failures degrade gracefully |

## Architecture

```mermaid
flowchart LR
    subgraph VS["VS Code extension · TypeScript"]
        IN["Selection · .ingredients · product JSON<br/>Markdown block · quick input · barcode"]
        X1["input.ts<br/>locate text + offset map"]
        C{{"cache.ts<br/>SHA-256 LRU"}}
        UI["Webview dashboard<br/>alerts · breakdown · export"]
        DX["Diagnostics + hover cards"]
    end

    subgraph PY["Python engine · stdlib only"]
        L1["1 · Parse & normalize<br/>parser.py · normalize.py"]
        LOC["locales.py<br/>locale_tables/he.json"]
        L2["2 · Match<br/>matcher.py"]
        DS[("Dataset<br/>JSON dir / JSON / SQLite")]
        L3["3 · Deterministic score<br/>scoring.py + alerts"]
        ALT["alternatives.py<br/>tips + catalog"]
        L4["4 · Optional LLM<br/>llm.py (advisory)"]
        R[["Report JSON<br/>schema_version 1"]]
    end

    IN --> X1 --> C
    C -- "hit (~4 ms)" --> UI
    C -- "miss: spawn python, JSON over stdio" --> L1
    LOC -.-> L1 & L2
    L1 --> L2
    DS --> L2
    L2 --> L3 --> ALT --> R
    L3 -. "read-only copy" .-> L4 -. "advisory fields only" .-> R
    R --> C
    C --> UI & DX
```

More detail: [architecture](docs/architecture.md) (layer contracts, offset mapping, error matrix) ·
[scoring model](docs/scoring.md) (every formula and constant) · [datasets](docs/datasets.md) ·
[performance & caching](docs/performance.md) · [manual verification](docs/manual-verification.md) ·
[deployment](docs/deploy.md) (Fly.io + Cloudflare Pages, no secrets in repo).

## Features

- **Command Palette:** `IngredientGuard: Analyze Ingredients` uses the selection, then the active
  file (`.ingredients`, product JSON, Markdown), then falls back to a quick-input box. Also:
  *Analyze Pasted Ingredient Text*, *Analyze by Barcode*, *Export Last Report as JSON*,
  *Clear Report Cache*, *Set/Clear LLM API Key*.
- **Webview dashboard:** grade badge, **alert badges** (e.g. *short list dominated by added sugar and
  palm fat*), expandable score breakdown with per-ingredient reasons, ingredient status table
  (matched / fuzzy / unmatched / additive, NOVA, flags, estimated share; RTL-aware), label statements,
  swap tips, higher-scoring catalog products, LLM panel and JSON export.
- **Diagnostics & hovers** for `.ingredients` files, product JSON (`ingredients_text`, including
  escaped strings) and Markdown ```` ```ingredients ```` blocks.
- **Smarter parsing:** "salt and pepper", "palm and/or sunflower oil" and Oxford-comma lists are split,
  while "mono- and diglycerides", "sweet and sour sauce" and any multi-word dataset name stay whole.
- **Label languages:** a JSON locale hook; a Hebrew seed table (`רכיבים:`, `עלול להכיל`, 78 terms + 23 class labels) is
  auto-detected from the script and leaves English results byte-identical.
- **Fast repeat runs:** deterministic report cache keyed on SHA-256 of request + settings + dataset/engine
  file signatures.
- **Data pipeline:** ingest Open Food Facts taxonomies and USDA FoodData Central CSVs, merge
  sources, build a SQLite store, validate alias collisions.
- **Zero runtime dependencies:** the engine is pure Python standard library; the extension has
  no npm runtime dependencies.
- **Opt-in local telemetry** (off by default): when enabled, analyses, cache hits and dataset
  lineage flow into a local SQLite store with a published `v_bi_*` view contract, feeding a
  self-contained HTML BI dashboard (`tools/bi_dashboard.py`). No data leaves your machine.
  Full schema, privacy model and Clear-Telemetry semantics in [docs/telemetry.md](docs/telemetry.md).

## Screenshots

<p>
<img src="docs/images/dashboard-alert.png" alt="Hebrew hazelnut cocoa spread: grade D 42/100 with a red HIGH sugar + fat dominance alert" width="410">
<img src="docs/images/dashboard-hebrew.png" alt="Hebrew whole-wheat crackers: grade A 100/100 with the whole-food bonus" width="410">
<img src="docs/images/ingredient-table.png" alt="Ingredient table: nested groups, CLASS rows, E-numbers, NOVA, flags and estimated share" width="410">
<img src="docs/images/alternatives.png" alt="Cleaner choices tips and higher-scoring catalog products for the hazelnut cocoa spread" width="410">
</p>

| Screenshot | Sample | Shows |
|---|---|---|
| Dashboard (top) | `choco-sandwich-cookies.json` | Grade E 32/100, summary chips, score breakdown, start of the ingredient table |
| Alert badge | `hebrew-hazelnut-cocoa-spread.ingredients` | Hebrew label (RTL) → red **HIGH** "dominated by added sugar and refined/palm fat (~58%)", grade D 42 |
| Clean label | `hebrew-whole-wheat-crackers.ingredients` | Hebrew label → every ingredient matched via locale synonyms, whole-food bonus, grade A 100 |
| Ingredient table | `choco-sandwich-cookies.json` | Nested sub-ingredients, `CLASS` rows such as *leavening*, E-numbers, per-ingredient NOVA, flags, estimated share |
| Alternatives | `hazelnut-cocoa-spread.json` | *Cleaner choices* tips, higher-scoring catalog product, engine/dataset version and report fingerprint |

**Hover cards.** Hovering an ingredient in a `.ingredients` file, product JSON or Markdown block shows a
card like these (exact text produced by `extension/src/hoverText.ts` for the sample files):

> **IngredientGuard** · `MATCHED` (exact · 100%)
>
> palm oil → **palm oil** (ig:palm\-oil)
>
> NOVA 2 · category: fat\_oil
>
> flags: `palm_oil` `refined_oil`
>
> Estimated share of product: ~25.0%

<sub>`palm oil` in `hazelnut-cocoa-spread.json`</sub>

> **IngredientGuard** · `UNMATCHED`
>
> sorbitol is not in the dataset. It was **not** guessed; a small uncertainty penalty applies.
>
> Nearest candidates (not applied): erythritol (0.56)

<sub>`sorbitol` in `chewy-granola-bar.md`</sub>

## Quick start

Prerequisites: **Python 3.10+**. For the extension also **Node.js 22+** and **VS Code 1.85+**.

### 1. Engine CLI (no install required)

```bash
# macOS / Linux
export PYTHONPATH=pipeline
python3 -m ingredientguard analyze --text "sugar, palm oil, citric acid" --format text
python3 -m ingredientguard analyze --file data/samples/products/strawberry-yogurt.json --pretty
```

```powershell
# Windows PowerShell
$env:PYTHONPATH = "pipeline"
python -m ingredientguard analyze --file data/samples/products/diet-cola.ingredients --format text
python -m ingredientguard analyze --text "Salt and pepper, yogurt (milk), sugar" --dairy-free-focus --strictness strict --format text
python -m ingredientguard analyze --text "רכיבים: קמח חיטה מלא, סוכר, שמן דקלים, מלח" --format text
```

Or install it as a command: `pip install -e pipeline`, then `ingredientguard analyze ...`.

### 2. VS Code extension (development host)

```bash
cd extension
npm install
npm run compile
code .          # then press F5 ("Run IngredientGuard Extension")
```

The development host opens `data/samples/products/`. Follow
[docs/manual-verification.md](docs/manual-verification.md) for the full live checklist (diagnostics,
hovers, dashboard, JSON export, cache, error handling).

### 3. Package a `.vsix`

```bash
cd extension
npm run package        # compiles, bundles pipeline + samples into extension/bundled/, runs vsce
code --install-extension ingredientguard-0.1.0.vsix
```

## Testing

```bash
# Python: pytest suites for the pipeline (parser, conjunctions, locales + Hebrew fixtures,
# normalizer, matcher, scoring & alerts, determinism, store, CLI, LLM fail-safe, ingest,
# telemetry, Postgres store, dbt silver schemas, eval runner) and for web/api (analyze
# parity, barcode + MoH labels, rate limit, security headers, structured logging).
python -m venv .venv
.venv/bin/pip install -r requirements-dev.txt        # Windows: .venv\Scripts\pip ...
.venv/bin/python -m pytest                           # Windows: .venv\Scripts\python -m pytest

# Extension: node:test suites (input extraction & offset mapping, cache keys/LRU/in-flight
# dedupe, diagnostics, hover, HTML escaping/CSP/alerts/RTL, plus integration tests that
# spawn the real Python engine, including a Hebrew fixture rendered end-to-end into the
# webview HTML).
cd extension && npm test

# Benchmark (feeds docs/performance.md)
python tools/benchmark.py --synthetic 20000,100000

# Labelled benchmark: ~100 Israeli + bilingual products graded against the engine
PYTHONPATH=pipeline python -m eval.runner                       # text summary, exit 1 if any fixture fails
PYTHONPATH=pipeline python -m eval.runner --format markdown     # artifact-ready report
```

CI (`.github/workflows/ci.yml`) runs both suites on Python 3.10 and 3.14 and Node 22.

## Configuration

| Setting | Default | Description |
|---|---|---|
| `ingredientGuard.pythonPath` | `""` | Interpreter; empty = `python3`/`python` (`python`/`py` on Windows) |
| `ingredientGuard.pipelinePath` | `""` | Folder containing the `ingredientguard` package; empty = bundled copy or `../pipeline` |
| `ingredientGuard.datasetPath` | `""` | Directory, `.json` or `.sqlite`; relative to the workspace; empty = bundled samples |
| `ingredientGuard.matchThreshold` | `0.86` | Fuzzy-match acceptance (0.5–1.0); below it items are `UNMATCHED` |
| `ingredientGuard.healthProfile.preferMinimallyProcessed` | `true` | Processing penalty ×1.4 |
| `ingredientGuard.healthProfile.flagAddedSugars` | `true` | Penalize and highlight added sugars (also counts sugars in the sugar + fat rule) |
| `ingredientGuard.healthProfile.dairyFreeFocus` | `false` | Penalize and highlight dairy |
| `ingredientGuard.healthProfile.strictness` | `balanced` | `relaxed` ×0.8 · `balanced` ×1.0 · `strict` ×1.25 on penalties |
| `ingredientGuard.showAlternatives` | `true` | Swap tips and catalog suggestions |
| `ingredientGuard.labelLocale` | `auto` | `auto` (detect script) · `en` · `he` |
| `ingredientGuard.cache.enabled` | `true` | Reuse reports for identical requests |
| `ingredientGuard.cache.maxEntries` | `100` | LRU size; `0` disables storage |
| `ingredientGuard.diagnostics.enabled` | `true` | Background diagnostics and hovers |
| `ingredientGuard.diagnostics.runOn` | `save` | `save` (open/save) or `type` (debounced 800 ms) |
| `ingredientGuard.engineTimeoutMs` | `20000` | Engine process timeout |
| `ingredientGuard.llm.provider` | `none` | `none`, `ollama`, `openai` (any OpenAI-compatible endpoint) |
| `ingredientGuard.llm.endpoint` | `""` | Base URL; empty = `http://localhost:11434` (Ollama) / `https://api.openai.com/v1` |
| `ingredientGuard.llm.model` | `""` | Empty = `llama3.2` for Ollama; required for OpenAI-compatible |
| `ingredientGuard.llm.timeoutMs` | `8000` | Per-request LLM timeout; the deterministic report is shown regardless |

**Secrets:** API keys are never stored in settings. Use **IngredientGuard: Set LLM API Key**
(VS Code SecretStorage); the key reaches the engine only via an environment variable. For CLI
use, copy `.env.example` to `.env` (git-ignored).

## Report contract (excerpt)

```jsonc
{
  "schema_version": 1,
  "engine": { "version": "0.1.0", "dataset_version": "sample-2026.12+…", "fingerprint": "sha256…" },
  "settings": { "threshold": 0.86, "profile": { … }, "locales": ["en"] },
  "score": 32, "grade": "E",
  "alerts": [ { "id": "sugar_fat_dominant", "level": "high", "message": "Short list dominated by …" } ],
  "summary": { "total": 17, "matched": 17, "fuzzy": 0, "unmatched": 0, "coverage": 1.0, "nova_estimate": 4, … },
  "breakdown": [ { "key": "added_sugars", "points": -25.0, "max": 25, "reasons": [ { "path": "1", "ingredient": "sugar", … } ] } ],
  "ingredients": [ { "path": "1", "raw": "sugar", "start": 117, "end": 122, "status": "MATCHED", "conjunction": false,
                     "method": "exact", "confidence": 1.0, "entry": { "id": "ig:sugar", "nova": 2, "flags": ["added_sugar"] } } ],
  "statements": ["May contain traces of milk"],
  "alternatives": { "tips": [ … ], "products": [ … ] },
  "llm": { "status": "disabled", "advisory": true, "explanation": null, "suggestions": [] }
}
```

## Project layout

```
IngredientGuard/
├── pipeline/ingredientguard/   Python engine: normalize, parser, locales (+ locale_tables/), store, matcher,
│                               scoring, alternatives, llm, product_input, analyze, cli, ingest/, telemetry/
├── extension/                  VS Code extension: commands, cache, webview, diagnostics, hover, telemetry/
├── data/samples/               Curated dataset (124 ingredients, 80 additives), tips, 13 product fixtures (2 Hebrew)
├── tests/python/               pytest suites + ingest fixtures
├── tests/extension/            node:test suites (pure modules + engine integration)
├── eval/                       Labelled Israeli + bilingual benchmark corpus (eval/fixtures/products.json) and runner
├── tools/benchmark.py          Spawn/load/analyze timings, synthetic large datasets
├── tools/bi_dashboard.py       Read-only HTML generator for the opt-in telemetry store
├── tools/prepush_check.py      Commit-set audit: secrets, artifacts, large files, URL placeholder
└── docs/                       architecture, scoring, datasets, performance, telemetry, manual verification, images/
```

## Publishing / forking

The canonical repository is `https://github.com/gilalfi/IngredientGuard`, and `extension/package.json`
→ `repository.url` points there. If you fork or republish, change that URL to your own repository. If it
is ever reset to the `YOUR_GITHUB_USERNAME` placeholder, `npm run package` prints a reminder and
`python tools/prepush_check.py --release` fails.

Before every push, audit what git would commit (secrets, build artifacts, large files):

```bash
python tools/prepush_check.py --release   # must print OK
git status --short                        # no .env, .venv/, node_modules/, out/, bundled/, *.vsix, *.sqlite
```

`extension/package-lock.json` is committed on purpose so CI's `npm ci` is reproducible.

## Limitations & Trade-offs

**Data**
- **Sample dataset coverage.** The bundled dataset is small and hand-curated, so real labels will produce
  some `UNMATCHED` items. They are shown explicitly, with a capped uncertainty penalty. Build a full dataset
  for broad coverage ([docs/datasets.md](docs/datasets.md)).
- **Full-scale data needs manual steps.** Open Food Facts taxonomies and USDA FDC CSVs must be downloaded
  yourself and converted with `ingest-off` / `ingest-usda` + `build-db`.
- **ODbL attribution.** Open Food Facts data is licensed under the Open Database License: credit Open Food
  Facts and share derived databases under ODbL if you redistribute them. USDA FDC is public domain.
- **`heuristic_nova`.** OFF publishes no per-ingredient NOVA tier. Bulk-ingested tiers are derived from
  taxonomy ancestry by documented rules, and entries no rule covers get NOVA 3 plus the `heuristic_nova` flag.
  Review them before trusting scores built on them.

**Scoring**
- **Not medical or dietary advice.** NOVA tiers, additive concern tiers and all constants are transparent
  editorial judgments, not a validated or regulatory nutrient-profiling system (e.g. Nutri-Score).
- **Ingredient-based only.** Nutrition-facts tables (grams of sugar, salt, energy) are ignored. Shares are
  estimated from list order unless percentages are declared. Percentages inside compound ingredients are
  read as "% of the parent".
- **Caps vs. dominance.** Per-component caps prevent any single dimension from dominating. The combined
  sugar + fat rule exists precisely because caps alone under-penalized short sugar/palm lists. Other
  combinations (e.g. salt + refined starch) have no joint rule yet.

**Parsing & languages**
- **Paired items** are split on standalone "and", "&" and "and/or" only. Unusual compound names that are in
  neither the protected list nor the dataset may be split; add them to the dataset to protect them.
- **Hebrew is a seed table**, not full support: 78 terms and 23 class labels, no plural/construct-state morphology.
  The prefix conjunction ו is split only when both sides are known dataset terms (so `סוכר ומלח` splits but
  `חומרי טעם וריח` stays whole). Other languages need a new `locale_tables/<code>.json`.

**Runtime**
- **Process per analysis.** Each uncached analysis spawns Python (~0.4 s on the sample dataset). At ~100k
  dataset entries one analysis exceeds 10 s, because the dataset and alias index are rebuilt every run. The
  cache only helps repeated requests. See [docs/performance.md](docs/performance.md) for numbers and
  the upgrade path (persistent alias index, trigram search, long-lived engine).
- **Cache invalidation** uses file size + mtime signatures, not content hashes. *Clear Report Cache* covers
  edge cases. With an LLM enabled, the first successful explanation is reused for identical input.
- **Barcode lookup** queries the public Open Food Facts API and needs network access; everything else
  runs offline.
- **UI verification.** The webview, hovers and diagnostics are covered by unit tests of the rendered HTML,
  CSP and offset mapping. The live window is verified manually with
  [docs/manual-verification.md](docs/manual-verification.md). There are no automated UI tests.

## License

[MIT](LICENSE). Sample data in `data/samples/` and the locale tables are original curated content released
under the same license. If you build datasets from Open Food Facts (ODbL) or USDA FoodData Central (public
domain), follow their respective terms.
