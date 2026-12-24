# Telemetry

Opt-in, local-only telemetry that feeds the BI dashboard. Nothing leaves your
machine. The feature is **off by default**; turning it on writes a few hundred
bytes per analysis to a SQLite file in the extension's per-OS global storage
directory.

The engine's deterministic contract is untouched — telemetry runs as a sidecar
and cannot affect the score, the report fingerprint, or analysis latency.

## Enabling it

| Setting | Default | Meaning |
|---|---|---|
| `ingredientGuard.telemetry.enabled` | `false` | Master switch. When off, no SQLite file is opened and the sidecar subprocess is never spawned. |
| `ingredientGuard.telemetry.captureRawText` | `false` | Also store `raw_text` / `normalized_text` columns in the lineage fact. When off, only a SHA-256 of each raw token is kept. |
| `ingredientGuard.telemetry.retentionDays` | `90` | Age (in days) at which fact rows are pruned on sidecar startup. |
| `ingredientGuard.telemetry.storePath` | `""` | Absolute path to the `telemetry.sqlite` file. Empty = `<globalStorageUri>/telemetry.sqlite`. |

Commands:
- **IngredientGuard: Clear Telemetry** — wipes facts + `dim_session` + `dim_health_profile`; **preserves** `dim_dataset` and `dim_dataset_entry` so future lineage inserts still satisfy their composite foreign key. Modal confirmation required.
- **IngredientGuard: Open BI Dashboard** — stub in the current release; use `tools/bi_dashboard.py` (below) until the in-extension view ships.
- **IngredientGuard: Export Telemetry** — stub; copy the SQLite file directly for now.

## Transport

```mermaid
flowchart LR
    subgraph EXT["VS Code extension"]
        X1[Session + UI events] --> COL["TS Collector<br/>(bounded ring buffer)"]
        X2["engine.ts<br/>runEngine()"] --> PY
    end
    subgraph PY["Python engine subprocess<br/>(per analysis)"]
        PY1["analyze_text()<br/>+ TelemetryContext"]
        PY2["StderrCollector<br/>stderr marker lines"]
        PY1 --> PY2
    end
    PY2 -. "__IG_TELEMETRY__ {json}" .-> COL
    COL --> SC["Python sidecar subprocess<br/>(long-lived)"]
    SC --> ST[("telemetry.sqlite<br/>(WAL, PRAGMA foreign_keys=ON)")]
```

- **Session / UI events** are emitted directly by the extension into the TS `Collector`, which pipes NDJSON over stdin to a long-lived Python sidecar.
- **`analysis_completed`** is emitted by the Python engine (the same subprocess that produces the report). It writes marker-prefixed lines to its own stderr; `engine.ts` tees them off and forwards them to the same Collector. Non-marker stderr still reaches the existing error path.
- The sidecar reads NDJSON from stdin and persists via `SqlWriter`. Each event is its own implicit transaction, so a single broken event cannot stop subsequent writes.
- Control messages share the stdin channel: `__IG_CONTROL__ {"command": "reset"}`.

## Schema

The store is one SQLite file with a fact-and-dim shape. Full DDL in
[`pipeline/ingredientguard/telemetry/migrations/001_initial.sql`](../pipeline/ingredientguard/telemetry/migrations/001_initial.sql).

### Dimensions

| Table | Grain | Preserved on Clear? |
|---|---|---|
| `dim_session` | VS Code window session | ❌ |
| `dim_dataset` | One row per dataset fingerprint | ✅ |
| `dim_dataset_entry` | One row per `(dataset_fingerprint, entry_id)` | ✅ |
| `dim_health_profile` | One row per profile fingerprint | ❌ |

Dataset dims are preserved on Clear because `fact_ingredient_lineage` has a
composite foreign key against them. Wiping them would make the next analysis's
lineage row fail its FK check.

### Facts

| Table | Grain |
|---|---|
| `fact_analysis` | One row per analysis (unique `report_fingerprint`). |
| `fact_score_breakdown` | One row per `(report_fingerprint, component_key)`. `cap_reached` is derived from `abs(points) + 0.05 >= max_magnitude`. |
| `fact_ingredient_lineage` | One row per leaf ingredient per analysis. `raw_text_hash` always set; `raw_text` only when `captureRawText=true`. |
| `fact_alert` | One row per `(report_fingerprint, alert_id)`. |
| `fact_ui_event` | Append-only: `webview_open`, `export_json`, `clear_cache`, `clear_telemetry`, `cache_hit`, `diag_run`, `hover_shown`. |
| `fact_collector_health` | One row per `(session_id, window_started_at)` tracking enqueued / flushed / dropped / flush_errors. |

Fact children of `fact_analysis` cascade on delete. The lineage FK uses SQLite
MATCH SIMPLE semantics, so an `UNMATCHED` row with `entry_id = NULL` bypasses
the parent-row lookup and is accepted; a non-null `entry_id` without a
matching `dim_dataset_entry` row is rejected.

### `v_bi_*` views — BI contract

Six views are published as a stable contract. Both `tools/bi_dashboard.py`
(the static HTML generator) and the planned Web/PWA layer consume these;
future refactors of the fact tables must keep the view signatures intact.

| View | Shape |
|---|---|
| `v_bi_operational` | `(day, analyses, cache_hit_rate, avg_duration_ms, avg_spawn_ms, avg_engine_ms, llm_ok, llm_timeouts, llm_errors)` |
| `v_bi_coverage` | `(day, dataset_fingerprint, dataset_version, avg_coverage, unmatched_total, ingredients_total)` |
| `v_bi_unmatched_hotlist` | `(raw_text_hash, sample_raw_text, occurrences, avg_nearest_distance, nearest_candidate_sample)` ordered by occurrences desc |
| `v_bi_lineage_flow` | `(source, method, status, n)` — Sankey-ready |
| `v_bi_score_components` | `(component_key, n_analyses, avg_points, cap_hit_rate, avg_reasons)` |
| `v_bi_dataset_quality` | `(dataset_fingerprint, dataset_version, built_at, ingredient_count, additive_count, heuristic_nova_count, heuristic_nova_ratio, times_used)` |

## Retention + VACUUM

Both run on sidecar startup, before any events are consumed:

1. Delete `fact_analysis` rows with `completed_at < now - retentionDays days`. Children cascade.
2. Delete `fact_ui_event` and `fact_collector_health` rows older than the same cutoff.
3. Delete orphan `dim_session` and `dim_health_profile` rows.
4. If `meta.last_vacuum_at` is missing or older than 7 days, run `VACUUM` and refresh the key.

Dataset dims are never pruned automatically.

## Privacy

| What is stored | When |
|---|---|
| Session metadata (platform, extension/engine version) | Always, when telemetry is on |
| Analysis metadata (fingerprint, score, timings, counts) | Always, when telemetry is on |
| Dataset entry metadata for entries the analysis referenced | Always, when telemetry is on |
| `raw_text_hash` (SHA-256 of each raw token) | Always, when telemetry is on |
| `raw_text` / `normalized_text` columns | **Only** when `captureRawText = true` |
| LLM API keys or request/response bodies | **Never** |
| Report fingerprints | Always — these are already deterministic, non-reversible SHA-256 hashes |

If you need to reproduce a user-reported issue without recording their
ingredient lists, keep `captureRawText` off and use the hash column to
distinguish distinct tokens.

## Viewing the data

Default path: zero deps, runs offline.

```bash
python tools/bi_dashboard.py \
  --store <globalStorageUri>/telemetry.sqlite \
  --out docs/bi_dashboard.html
```

The output is a single self-contained HTML file with inline SVG charts and an
embedded manifest. No CDN fetches, no `<script>` tags.

Optional DuckDB path (useful once the store grows large):

```bash
python tools/bi_dashboard.py --duckdb --store ... --out ...
```

Reads the SQLite file via DuckDB's `sqlite_scanner`. Falls back to stdlib
`sqlite3` with a warning if `duckdb` is not installed.

## Tests to look at if you change this

- `tests/python/test_telemetry_store.py` — migrations idempotent; PRAGMAs; FK cascades; NULL `entry_id` path.
- `tests/python/test_telemetry_writer.py` — dim upserts, composite-FK ordering, bad-event isolation.
- `tests/python/test_telemetry_sidecar.py` — retention, VACUUM scheduling, reset preserves dataset dims, `main()` stdin round-trip.
- `tests/python/test_telemetry_integration.py` — live engine subprocess + sidecar subprocess end-to-end.
- `tests/python/test_bi_dashboard.py` — view loading, self-contained HTML, CLI.
- `tests/extension/telemetry.collector.test.ts` — ring buffer, disabled-path (zero spawn), `sendControl`, retentionDays forwarded.
- `tests/extension/telemetry.engine.test.ts` — live Python engine emits one `analysis_completed` per call; zero events when telemetry is absent.
- `tests/extension/telemetry.session.test.ts` — ULID shape and ordering.
