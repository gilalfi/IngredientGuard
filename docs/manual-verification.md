# Manual verification in a live VS Code window (F5)

Automated tests cover the engine, the extension's pure modules and the engine process boundary. The
items below need a real VS Code window: the webview, hovers, diagnostics rendering, file dialogs. Run this
checklist before a release and when capturing screenshots.

## 0. Prepare

```bash
cd extension
npm install
npm run compile          # must print nothing after "tsc -p ./" (zero errors)
npm test                 # all tests pass
```

1. Open the `extension/` folder in VS Code (`code extension`).
2. Press **F5** (launch config *Run IngredientGuard Extension*). A second window, the
   **Extension Development Host**, opens on `data/samples/products/`.
3. In that window, open **View → Output** and select **IngredientGuard** in the dropdown. Each analysis
   logs a line with score, timing and `engine run` / `cache hit`.

If you see "Python interpreter … not found", set `ingredientGuard.pythonPath` (e.g. the repo's
`.venv\Scripts\python.exe`) and retry.

## 1. Diagnostics

| # | Step | Expected |
|---|---|---|
| 1.1 | Open `chewy-granola-bar.md` | Within ~1 s, squiggles appear inside the ```` ```ingredients ```` block only, not in the prose |
| 1.2 | Open the **Problems** panel | Entries from source `IngredientGuard`: **Warning** on `partially hydrogenated soybean oil` (trans fat) and `BHT for freshness` (high-concern additive); **Info** on `sorbitol` (UNMATCHED) and the sugars (added sugar) |
| 1.3 | Open `diet-cola.ingredients` | Warning on `aspartame`; info on `phosphoric acid`, `acesulfame K`; no diagnostic on the "Contains a source of phenylalanine" sentence |
| 1.4 | Open `hazelnut-cocoa-spread.json` | Diagnostics sit exactly on words inside the `ingredients_text_en` string, not shifted |
| 1.5 | Settings: set `healthProfile.dairyFreeFocus` = true | `skimmed milk powder` in the spread gains a Warning without reopening the file |
| 1.6 | Settings: set `healthProfile.flagAddedSugars` = false | Added-sugar infos disappear |
| 1.7 | Type a character in `diet-cola.ingredients` | Its diagnostics clear (stale offsets); they return on save |
| 1.8 | Open `package.json` of the extension | No IngredientGuard diagnostics (no ingredient field) |

## 2. Hover cards

| # | Step | Expected |
|---|---|---|
| 2.1 | Hover `palm oil` in `hazelnut-cocoa-spread.json` | Card: `MATCHED (exact · 100%)`, `palm oil → palm oil (ig:palm-oil)`, `NOVA 2 · category: fat_oil`, flags `palm_oil` `refined_oil`, estimated share |
| 2.2 | Hover `sorbitol` in the granola bar | Card says UNMATCHED, "**not** guessed", lists nearest candidates as *not applied* |
| 2.3 | Hover `chocolate chips (` (the group head) | Card says compound ingredient; hovering `cocoa butter` inside it shows the child's own card |
| 2.4 | Hover `lecithins (soya)` | `MATCHED`, `E322 · emulsifier`, concern tier `low` |

## 3. Webview dashboard

| # | Step | Expected |
|---|---|---|
| 3.1 | With `choco-sandwich-cookies.json` active, run **IngredientGuard: Analyze Ingredients** | Panel opens beside the editor titled `IngredientGuard: E (32)`; grade badge red **E 32/100** |
| 3.2 | Inspect the header | Product name, category `cookie`, source `json`, profile `balanced`, label language `en` |
| 3.3 | Click each breakdown row | Expands to per-ingredient reasons; bars are proportional (Added sugars bar full at -25/25) |
| 3.4 | Ingredients table | Nested rows indented (`Enriched wheat flour` children); GROUP/CLASS rows italic; statuses colored |
| 3.5 | Bottom sections | "Label statements": *May contain traces of milk*; tips; "Higher-scoring products": Date & Almond Cookies, Oat & Honey Biscuits |
| 3.6 | Select only `sugar, palm oil, citric acid` in any file and run Analyze | Red **HIGH** alert badge "Short list dominated by added sugar and refined/palm fat"; grade E |
| 3.7 | Command **IngredientGuard: Analyze Pasted Ingredient Text**, paste `רכיבים: סוכר, שמן דקלים, מלח` | Rows render right-to-left correctly; header shows `label language: en+he`; 0 unmatched |
| 3.8 | Toggle the VS Code theme (light/dark/high contrast) | Text and badges remain readable |
| 3.9 | Developer: *Open Webview Developer Tools* → Console | No CSP violations or script errors |
| 3.10 | Open `hebrew-hazelnut-cocoa-spread.ingredients`, run Analyze | Header `label language: en+he (RTL)`; red HIGH sugar + fat badge; Hebrew rows right-aligned; the nested `לציטין סויה` row is indented from the right; grade D; statement `עלול להכיל בוטנים ושקדים` listed, not scored |
| 3.11 | Open `hebrew-whole-wheat-crackers.ingredients`, run Analyze | Grade A, no alert badges, 0 unmatched; hover over `שמן זית` shows `olive oil` (`locale synonym`) |

## 4. JSON export

| # | Step | Expected |
|---|---|---|
| 4.1 | Click **Export JSON** in the dashboard | Save dialog defaults to `ingredientguard-report.json` in the workspace |
| 4.2 | Save and open the file | Valid JSON with `schema_version: 1`, `engine.fingerprint`, `alerts`, `breakdown`, `ingredients` |
| 4.3 | Run **IngredientGuard: Export Last Report as JSON** from the palette | Same behavior |
| 4.4 | Re-run the same analysis twice, export both | Files are byte-identical (determinism) |

## 5. Cache & errors

| # | Step | Expected |
|---|---|---|
| 5.1 | Run Analyze twice on the same selection | Output channel: first `engine run` (~0.4 s), second `cache hit` (a few ms) |
| 5.2 | Edit `data/samples/ingredients.json` (add a synonym), run again | `engine run` (dataset signature changed) |
| 5.3 | **IngredientGuard: Clear Report Cache** | Message with entries cleared and hit/miss counts |
| 5.4 | Set `ingredientGuard.datasetPath` to `missing/` and analyze | Error notification "Dataset not found…" with a hint; no crash |
| 5.5 | Set `ingredientGuard.pythonPath` to `nope` and analyze | "Python interpreter 'nope' not found" with **Open Settings** button |
| 5.6 | Set `llm.provider` = `ollama` with Ollama **not** running | Report still renders; LLM panel shows `error` or `timeout`, labeled advisory |

## 6. Packaging

```bash
npm run package
```

Expected: `DONE Packaged: …ingredientguard-0.1.0.vsix` with **no `WARNING` lines from vsce**. The only extra
line allowed is the project's own `NOTE: package.json repository.url is still a placeholder` until you
set your GitHub URL. Install with `code --install-extension ingredientguard-0.1.0.vsix` and repeat
sections 1–4 in a normal window. This exercises the *bundled* engine instead of `../pipeline`.

## 7. Screenshots

Capture into `docs/images/` (see `docs/images/README.md` for names and framing). The main README
already references them by filename, so a fresh capture updates the rendered page as soon as it
replaces the file on disk.
