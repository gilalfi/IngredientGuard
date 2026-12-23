# Datasets

## Schema

A dataset is a set of **ingredient** and **additive** records. Any of these layouts load with
`DatasetStore.load(path)`:

| Layout | Example |
|---|---|
| Directory with `ingredients.json` and/or `additives.json` | `data/samples/` |
| Single JSON with `ingredients` and `additives` arrays | output of `ingest-off` / `build-db --out x.json` |
| SQLite (`.sqlite`, `.db`) | output of `build-db --out x.sqlite` |

```jsonc
// ingredient
{"id": "ig:sugar", "name": "sugar", "synonyms": ["sucrose", "cane sugar"],
 "category": "sweetener", "nova": 2, "flags": ["added_sugar"], "source": "sample"}

// additive (code is any E-number / INS form; canonicalized to E330, E150d, E160a(ii) ...)
{"code": "E330", "name": "citric acid", "synonyms": [], "function": "acidity regulator",
 "risk": "low", "nova": 3, "flags": []}
```

* `nova` (1–4) is a NOVA-*style* processing tier for the ingredient itself.
* `risk` ∈ `low | unrated | moderate | high`: an editorial concern tier, not a regulatory status.
* Recognized flags: `whole_food`, `whole_grain`, `refined_grain`, `added_sugar`, `dairy`,
  `palm_oil`, `refined_oil`, `trans_fat`, `sodium`, `neutral`, `ultra_processed_marker`,
  `artificial_sweetener`, `azo_dye`, `fortification`, … (unknown flags are kept and displayed).
* Aliases (name + synonyms) are normalized with the same function as label text. Alias
  collisions are reported by `ingredientguard validate`; the first entry wins.

Records with a missing name or an invalid `nova` are skipped with a warning; the rest still load.

## Bundled samples

`data/samples/` holds 124 ingredients, 80 additives (844 aliases), swap tips and 13 product
fixtures (`.json`, `.ingredients`, `.md`). They are small, curated and hand-labeled so the whole
project works offline in seconds. Several fixtures deliberately include items the dataset does
not know (`sorbitol`) to show `UNMATCHED` handling.

## Full-scale data (manual steps)

Large public datasets are **not** downloaded automatically.

### Open Food Facts taxonomies (ODbL)

1. Download `taxonomies/ingredients.txt` and `taxonomies/additives.txt` from the
   `openfoodfacts/openfoodfacts-server` GitHub repository into `data/raw/off/`.
2. Convert them:
   ```bash
   PYTHONPATH=pipeline python -m ingredientguard ingest-off \
     --ingredients data/raw/off/ingredients.txt --additives data/raw/off/additives.txt \
     --out build/off.json
   ```
3. OFF publishes no per-ingredient NOVA tier. `ingest/off_taxonomy.py` derives tiers and flags from
   taxonomy ancestry using an ordered rule table (`INGREDIENT_RULES`); entries that match no rule
   get NOVA 3 plus the `heuristic_nova` flag. Additive risk maps from the
   `efsa_evaluation_overexposure_risk` property where present, otherwise `unrated`.
4. ODbL requires attribution and share-alike for derived databases. Keep the `source` field and
   credit Open Food Facts if you redistribute the built dataset.

### USDA FoodData Central (public domain)

1. Download the FDC "Full Download of All Data Types" CSV bundle and extract `food.csv` and
   `food_category.csv` into `data/raw/fdc/`.
2. Convert Foundation + SR Legacy foods:
   ```bash
   PYTHONPATH=pipeline python -m ingredientguard ingest-usda \
     --food-csv data/raw/fdc/food.csv --category-csv data/raw/fdc/food_category.csv \
     --out build/usda.json
   ```
   Tiers come from FDC food categories (`CATEGORY_RULES` in `ingest/usda_fdc.py`). Branded foods
   are excluded by default: they are *products*, not ingredients.

### Merge and build a SQLite store

Earlier sources win on duplicate ids, so curated samples take precedence over bulk ingests:

```bash
PYTHONPATH=pipeline python -m ingredientguard build-db \
  --source data/samples --source build/off.json --source build/usda.json \
  --out build/ingredientguard.sqlite
PYTHONPATH=pipeline python -m ingredientguard validate --dataset build/ingredientguard.sqlite
```

Then set `ingredientGuard.datasetPath` to `build/ingredientguard.sqlite`.

### Scaling notes

* Every engine run loads the dataset and builds an in-memory alias index, and fuzzy matching
  scans candidates with `difflib`. That is instant for the samples; for full OFF/FDC builds,
  measure first, and if needed replace `_fuzzy_candidates` with an n-gram or rapidfuzz index
  (the matcher interface stays the same) or keep a long-lived engine process.
* Review alias collisions after merging large sources: generic words (e.g. "oil") can shadow
  specific entries.
