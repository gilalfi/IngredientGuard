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

export const MARKET_VIEWS = [
  'market_category_summary',
  'market_top_offenders',
] as const;

export type MarketViewName = (typeof MARKET_VIEWS)[number];

export interface MarketManifest {
  schema_version: number;
  generated_at: string;
  source: string;
  kind: string;
  category_count: number;
  product_count: number;
  dataset_version: string;
  moh_thresholds_per_100g: {
    sugars_g: number;
    salt_g: number;
    saturated_fat_g: number;
  };
}

export interface MarketCategory {
  category: string;
  product_count: number;
  grade_counts: Record<'A' | 'B' | 'C' | 'D' | 'E', number>;
  nova_counts: Record<'1' | '2' | '3' | '4', number>;
  with_added_sugar: number;
  with_palm_oil: number;
  red_sticker_free_nova_4: number;
}

export interface MarketCategorySummary {
  schema_version: number;
  generated_at: string;
  categories: MarketCategory[];
  moh_thresholds?: {
    sugars_100g: number;
    salt_100g: number;
    saturated_fat_100g: number;
  };
}

export interface MarketOffender {
  category: string;
  product_name: string;
  barcode: string | null;
  score: number;
  grade: string;
  nova: number;
  flags: string[];
}

export interface MarketTopOffenders {
  schema_version: number;
  generated_at: string;
  offenders: MarketOffender[];
}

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


// --------------------------------------------------- Market BI (public-catalogue)

export type MarketManifestResult =
  | { ok: true; manifest: MarketManifest }
  | { ok: false; status: number; detail: string };

export type MarketDataResult<T> =
  | { ok: true; payload: T }
  | { ok: false; status: number; detail: string };

export async function fetchMarketManifest(signal?: AbortSignal): Promise<MarketManifestResult> {
  try {
    const resp = await fetchJson('/api/bi/market/manifest', signal);
    if (!resp.ok) {
      return { ok: false, status: resp.status, detail: `HTTP ${resp.status}` };
    }
    return { ok: true, manifest: (await resp.json()) as MarketManifest };
  } catch (err) {
    return { ok: false, status: 0, detail: err instanceof Error ? err.message : String(err) };
  }
}

async function fetchMarketJson<T>(view: MarketViewName, signal?: AbortSignal): Promise<MarketDataResult<T>> {
  try {
    const resp = await fetchJson(`/api/bi/market/${view}`, signal);
    if (!resp.ok) {
      return { ok: false, status: resp.status, detail: `HTTP ${resp.status}` };
    }
    return { ok: true, payload: (await resp.json()) as T };
  } catch (err) {
    return { ok: false, status: 0, detail: err instanceof Error ? err.message : String(err) };
  }
}

/** Fetch the Market BI manifest + both payloads in parallel, returning
 *  `null` for any 404 so the dashboard renders per-panel fallbacks.
 */
export async function fetchMarketBI(
  signal?: AbortSignal,
): Promise<{
  manifest: MarketManifest | null;
  manifestError?: string;
  categorySummary: MarketCategorySummary | null;
  topOffenders: MarketTopOffenders | null;
}> {
  const [manifest, summary, offenders] = await Promise.all([
    fetchMarketManifest(signal),
    fetchMarketJson<MarketCategorySummary>('market_category_summary', signal),
    fetchMarketJson<MarketTopOffenders>('market_top_offenders', signal),
  ]);
  return {
    manifest: manifest.ok ? manifest.manifest : null,
    manifestError: manifest.ok ? undefined : manifest.detail,
    categorySummary: summary.ok ? summary.payload : null,
    topOffenders: offenders.ok ? offenders.payload : null,
  };
}
