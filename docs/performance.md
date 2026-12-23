# Performance & caching

## How an analysis runs

Every analysis the extension requests starts a fresh Python process:

```
spawn python  →  import ingredientguard  →  load dataset + build alias index  →  parse/match/score  →  JSON on stdout
```

This keeps the extension stateless and crash-proof: no daemon to supervise, no stale state after you
edit the dataset or engine code, and a hung run is simply killed after `ingredientGuard.engineTimeoutMs`.

## Measured costs

Measured with `python tools/benchmark.py --runs 7 --synthetic 20000,100000`
(Windows 10, Python 3.10, consumer laptop; medians). Re-run it on your own machine and dataset.

| Step | Median |
|---|---|
| Python interpreter start (`python -c pass`) | 129 ms |
| **Full CLI analysis, sample dataset** (spawn + imports + load + analyze + catalog alternatives) | **410 ms** |
| Load sample dataset in-process (204 entries, 844 aliases) | 13 ms |
| Analyze in-process, dataset already loaded | 22 ms |
| Load JSON dataset with +20,000 entries | 1.27 s |
| Load SQLite dataset with +20,000 entries | 1.51 s |
| Analyze with +20,000 entries (one fuzzy lookup) | 0.92 s |
| Load JSON dataset with +100,000 entries | 6.6 s |
| Load SQLite dataset with +100,000 entries | 8.5 s |
| Analyze with +100,000 entries (one fuzzy lookup) | 4.5 s |
| **Extension cache hit** (SHA-256 key + file-signature stats) | **≈ 4 ms** |

## Why spawn-per-call is fine for the bundled/small datasets

* ~0.4 s per analysis is below the threshold that matters for explicit commands, and diagnostics run on
  open/save (or debounced while typing), never per keystroke.
* The work is dominated by interpreter start and imports, which a cache hit avoids entirely.
* Zero long-lived state means a dataset edit or `git pull` of the engine is picked up on the next run.

## Why it is *not* fine for multi-GB datasets

Each run reloads the dataset and rebuilds the alias index, so cost grows linearly with dataset size, and an
`UNMATCHED` item triggers a `difflib` scan that is also linear. At ~100k entries a single uncached
analysis takes > 10 s.

## Why SQLite is currently no faster than JSON (and when it would be)

**Short answer:** the storage format is not the bottleneck. Today SQLite is used as a *file format*, not as
a *query engine*. Both backends feed the same in-memory rebuild on every process start, and the rebuild
dominates.

What `DatasetStore.load()` does on every invocation, whichever backend is used:

1. **Read every row.** JSON: one C-accelerated `json.loads` of the whole file. SQLite: `SELECT * FROM entries`,
   then two small `json.loads` calls per row for the `flags`/`synonyms` columns.
2. **Rebuild `Entry` objects** and validate them (`from_records`).
3. **Re-normalize every alias** (`normalize_text`: Unicode NFKD, accent stripping char by char, spelling map)
   to rebuild the in-memory `aliases` dict, the sorted fuzzy-name list and the token-sorted index.
4. **Re-hash the whole dataset** (canonical JSON of all entries → SHA-256) for `dataset_version`.

Profile of one load with +100,000 entries (200,851 aliases), via `cProfile`, which inflates absolute times
roughly 1.5×:

| Phase | JSON | SQLite |
|---|---|---|
| Raw read/decode (outside the profiler) | 0.39 s (`json.loads`) | 0.45 s (fetch + 200k per-row `json.loads`) |
| Normalize 200,851 aliases (step 3) | **6.1 s** (~62%) | **4.7 s** (~52%) |
| Build/validate entries (step 2) | 1.1 s | 1.3 s |
| Dataset fingerprint (step 4) | 0.9 s | 0.6 s |
| Total `load()` | 9.8 s | 9.1 s |

So reading is under 5% of the cost, and SQLite even does slightly *more* decoding work than JSON. The
`aliases` table that `build-db` writes already stores every alias pre-normalized with a primary-key index,
but the loader ignores it and recomputes everything. Measured: **one indexed lookup
`SELECT entry_id FROM aliases WHERE alias = ?` takes ~0.4 ms** at this size, versus ~6.6 s (uncached) to
load the dataset so that an in-memory dict lookup becomes possible.

SQLite only wins when the engine stops loading the whole dataset per call:

| Approach | What changes | Expected effect | Cost |
|---|---|---|---|
| **Targeted indexed queries** | Exact/variant lookups go to `aliases` (`WHERE alias IN (…)`); fingerprint read from the `meta` table instead of recomputed | Per-call work ∝ label length (~20–100 lookups × <1 ms), not dataset size | Fuzzy search still needs an index (next row) |
| **Trigram / FTS5 candidate search** | Replace the in-memory `difflib` scan with an SQLite FTS5 trigram table (or `rapidfuzz` over a prefiltered set) | Fuzzy lookups become sub-linear | Schema migration, tokenizer tuning |
| **Persistent worker** | One long-lived engine process per VS Code window (JSON-RPC over stdio) keeps the loaded store in memory | Pay the ~7–10 s load once per session; then ~20 ms analyses | Process supervision, memory residency (~hundreds of MB), invalidation on dataset edits |

None is implemented yet. `DatasetStore`'s lookup methods (`resolve_alias`, `get_additive`) and the matcher's
`_fuzzy_candidates` are the only call sites to swap, so the first two options don't touch the parser,
scoring or report contract. For the bundled sample (204 entries) none of this matters: load takes 13 ms.

**Interview one-liner:** *"SQLite is a storage format here, not a query engine. Every CLI call rebuilds the
full normalized alias index in memory, which is 50–60% of load time, so storage choice barely moves the
number. Indexed alias queries are ~0.4 ms each. The fix is to query the pre-normalized `aliases` table, or
keep a warm worker, rather than to switch formats."*

## The report cache (extension)

`extension/src/cache.ts` keeps an in-memory LRU of reports for the current VS Code session.

**Key** = SHA-256 of a canonical (sorted-key) JSON of:

| Part | Why |
|---|---|
| The full engine request: text, source, product metadata, dataset path, threshold, health profile, label locale, LLM provider/endpoint/model/timeout, alternatives flag | Any setting that can change the output changes the key |
| Dataset signature: `path:size:mtime` of every `.json`/`.sqlite`/`.db` file under the dataset path | Editing or rebuilding the dataset invalidates |
| Engine signature: `path:size:mtime` of every `.py`/`.json` file in the `ingredientguard` package | Editing engine code or locale tables invalidates |
| Whether an LLM API key is set (boolean only, never the key) | Adding a key changes LLM output |

**Policy**

* Only reports with `llm.status` `disabled` or `ok` are stored; LLM `timeout`/`error`/`partial` results and
  engine errors are always retried.
* Barcode lookups are never cached (they depend on a remote database).
* Identical concurrent requests (e.g. diagnostics on save + the Analyze command) share one engine run.
* Size limit `ingredientGuard.cache.maxEntries` (default 100, LRU); `0` or `ingredientGuard.cache.enabled = false`
  disables it; **IngredientGuard: Clear Report Cache** empties it and shows hit/miss counts. The Output
  channel logs `cache hit` / `engine run` per analysis.

**Trade-offs and limits**

* Signatures use size + mtime, not content hashes: cheap (~4 ms) but a file rewritten with identical size
  within the same millisecond would not invalidate. Use *Clear Report Cache* if you edit data with tools
  that preserve mtimes.
* With an LLM enabled, a cached `ok` explanation is reused for identical input. LLM output is not
  deterministic, so you see the first successful explanation rather than a fresh one.
* The cache is per window and in memory only: nothing is written to disk, and nothing survives a reload.
* The engine's `fingerprint` field covers (text, dataset content hash, threshold, profile, locales, engine
  version) and is what you compare across machines. The cache key is a local, cheaper superset used only
  to skip process launches.
