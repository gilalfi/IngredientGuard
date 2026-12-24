import type {
  CoverageRow,
  DatasetQualityRow,
  LineageFlowRow,
  Manifest,
  OperationalRow,
  ScoreComponentRow,
  UnmatchedRow,
} from '../../src/lib/api/bi';

export const MANIFEST: Manifest = {
  schema_version: 1,
  generated_at: '2026-12-24T00:00:00Z',
  source: 'telemetry.sqlite',
  dataset_version: 'sample-2026.12+abc123',
  k_anonymity_floor: 5,
  redacted_columns: ['normalized_text', 'raw_text', 'sample_raw_text'],
  row_counts: {
    v_bi_operational: 3,
    v_bi_coverage: 3,
    v_bi_unmatched_hotlist: 2,
    v_bi_lineage_flow: 3,
    v_bi_score_components: 2,
    v_bi_dataset_quality: 1,
  },
};

export const OPERATIONAL: OperationalRow[] = [
  { day: '2026-12-22', analyses: 4, cache_hit_rate: 0.25, avg_duration_ms: 420, avg_spawn_ms: 30, avg_engine_ms: 380, llm_ok: 2, llm_timeouts: 0, llm_errors: 0 },
  { day: '2026-12-23', analyses: 7, cache_hit_rate: 0.4, avg_duration_ms: 390, avg_spawn_ms: 28, avg_engine_ms: 350, llm_ok: 3, llm_timeouts: 1, llm_errors: 0 },
  { day: '2026-12-24', analyses: 12, cache_hit_rate: 0.6, avg_duration_ms: 350, avg_spawn_ms: 24, avg_engine_ms: 320, llm_ok: 7, llm_timeouts: 0, llm_errors: 1 },
];

export const COVERAGE: CoverageRow[] = [
  { day: '2026-12-22', dataset_fingerprint: 'ds-a', dataset_version: 'sample', avg_coverage: 0.9, unmatched_total: 2, ingredients_total: 20 },
  { day: '2026-12-23', dataset_fingerprint: 'ds-a', dataset_version: 'sample', avg_coverage: 0.85, unmatched_total: 3, ingredients_total: 20 },
  { day: '2026-12-24', dataset_fingerprint: 'ds-a', dataset_version: 'sample', avg_coverage: 0.95, unmatched_total: 1, ingredients_total: 20 },
];

export const UNMATCHED: UnmatchedRow[] = [
  { raw_text_hash: 'aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa', occurrences: 12, avg_nearest_distance: 0.35, nearest_candidate_sample: 'ig:borax' },
  { raw_text_hash: 'bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb', occurrences: 7, avg_nearest_distance: 0.44, nearest_candidate_sample: null },
];

export const LINEAGE: LineageFlowRow[] = [
  { source: 'curated', method: 'exact', status: 'MATCHED', n: 32 },
  { source: 'curated', method: 'fuzzy', status: 'FUZZY', n: 4 },
  { source: 'none', method: 'none', status: 'UNMATCHED', n: 6 },
];

export const COMPONENTS: ScoreComponentRow[] = [
  { component_key: 'added_sugars', n_analyses: 8, avg_points: -15.5, cap_hit_rate: 0.4, avg_reasons: 2.3 },
  { component_key: 'whole_foods', n_analyses: 8, avg_points: 3.1, cap_hit_rate: 0, avg_reasons: 1.1 },
];

export const QUALITY: DatasetQualityRow[] = [
  {
    dataset_fingerprint: 'ds-a',
    dataset_version: 'sample-2026.12+abc123',
    built_at: '2026-11-15T00:00:00Z',
    ingredient_count: 124,
    additive_count: 80,
    heuristic_nova_count: 3,
    heuristic_nova_ratio: 0.024,
    times_used: 14,
  },
];
