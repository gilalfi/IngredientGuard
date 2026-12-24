// BI client: fetches sanitized snapshots served by `/api/bi/*`.
//
// The row shapes mirror `pipeline/ingredientguard/telemetry/migrations/001_initial.sql`
// and `tools/bi_dashboard.py` — same columns, same meaning — so the
// dashboard view in web/app and the local HTML generator stay compatible.
//
// The server (web/api/app/bi.py) only serves files produced by
// `tools/bi_snapshot.py`, which drops `raw_text`, `normalized_text` and
// `sample_raw_text`, and applies an `occurrences >= 5` k-anonymity floor
// on `v_bi_unmatched_hotlist`. We trust those invariants here; the
// dashboard renderer never reads a `raw_text*` column even if one were
// present.

import { apiBase } from './analyze';

export const BI_VIEWS = [
  'v_bi_operational',
  'v_bi_coverage',
  'v_bi_unmatched_hotlist',
  'v_bi_lineage_flow',
  'v_bi_score_components',
  'v_bi_dataset_quality',
] as const;

export type BiViewName = (typeof BI_VIEWS)[number];

export interface Manifest {
  schema_version: number;
  generated_at: string;
  source: string;
  dataset_version: string | null;
  k_anonymity_floor: number;
  redacted_columns: string[];
  row_counts: Partial<Record<BiViewName, number>>;
}

export interface OperationalRow {
  day: string;
  analyses: number;
  cache_hit_rate: number;
  avg_duration_ms: number | null;
  avg_spawn_ms: number | null;
  avg_engine_ms: number | null;
  llm_ok: number;
  llm_timeouts: number;
  llm_errors: number;
}

export interface CoverageRow {
  day: string;
  dataset_fingerprint: string;
  dataset_version: string;
  avg_coverage: number;
  unmatched_total: number;
  ingredients_total: number;
}

export interface UnmatchedRow {
  raw_text_hash: string;
  occurrences: number;
  avg_nearest_distance: number | null;
  nearest_candidate_sample: string | null;
}

export interface LineageFlowRow {
  source: string;
  method: string;
  status: string;
  n: number;
}

export interface ScoreComponentRow {
  component_key: string;
  n_analyses: number;
  avg_points: number;
  cap_hit_rate: number;
  avg_reasons: number;
}

export interface DatasetQualityRow {
  dataset_fingerprint: string;
  dataset_version: string;
  built_at: string;
  ingredient_count: number;
  additive_count: number;
  heuristic_nova_count: number;
  heuristic_nova_ratio: number | null;
  times_used: number;
}

export type BiRow =
  | OperationalRow
  | CoverageRow
  | UnmatchedRow
  | LineageFlowRow
  | ScoreComponentRow
  | DatasetQualityRow;

export type BiViewResult<T> =
  | { ok: true; rows: T[] }
  | { ok: false; status: number; detail: string };

export type BiManifestResult =
  | { ok: true; manifest: Manifest }
  | { ok: false; status: number; detail: string };

async function fetchJson(path: string, signal?: AbortSignal): Promise<Response> {
  return fetch(`${apiBase()}${path}`, {
    method: 'GET',
    headers: { Accept: 'application/json' },
    signal,
    credentials: 'omit',
    // The server sets long max-age; defer to the browser's HTTP cache.
    cache: 'default',
  });
}

export async function fetchManifest(signal?: AbortSignal): Promise<BiManifestResult> {
  try {
    const resp = await fetchJson('/api/bi/manifest', signal);
    if (!resp.ok) {
      return { ok: false, status: resp.status, detail: `HTTP ${resp.status}` };
    }
    const manifest = (await resp.json()) as Manifest;
    return { ok: true, manifest };
  } catch (err) {
    return { ok: false, status: 0, detail: err instanceof Error ? err.message : String(err) };
  }
}

export async function fetchView<T extends BiRow = BiRow>(
  view: BiViewName,
  signal?: AbortSignal,
): Promise<BiViewResult<T>> {
  try {
    const resp = await fetchJson(`/api/bi/${view}`, signal);
    if (!resp.ok) {
      return { ok: false, status: resp.status, detail: `HTTP ${resp.status}` };
    }
    const rows = (await resp.json()) as T[];
    return { ok: true, rows };
  } catch (err) {
    return { ok: false, status: 0, detail: err instanceof Error ? err.message : String(err) };
  }
}

/** Convenience: fetch the manifest + every view in parallel and return a
 *  map of view → rows (or `null` when the server returned 404). */
export async function fetchDashboard(
  signal?: AbortSignal,
): Promise<{
  manifest: Manifest | null;
  views: Record<BiViewName, BiRow[] | null>;
  manifestError?: string;
}> {
  const [manifestResult, ...viewResults] = await Promise.all([
    fetchManifest(signal),
    ...BI_VIEWS.map((v) => fetchView(v, signal)),
  ]);
  const views = {} as Record<BiViewName, BiRow[] | null>;
  BI_VIEWS.forEach((name, index) => {
    const result = viewResults[index];
    views[name] = result.ok ? result.rows : null;
  });
  return {
    manifest: manifestResult.ok ? manifestResult.manifest : null,
    views,
    manifestError: manifestResult.ok ? undefined : manifestResult.detail,
  };
}
