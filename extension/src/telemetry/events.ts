// Telemetry event schema — TypeScript mirror of
// `pipeline/ingredientguard/telemetry/events.py`.
//
// The `CATALOG` constant below is the canonical schema contract. Its inner
// object must be strict-JSON-parseable (double-quoted keys and strings, no
// trailing commas, no comments) so that the Python parity test can read it
// without a TypeScript compiler. Drift between CATALOG here and
// `CATALOG` in `events.py` is caught by
// `tests/python/test_telemetry_schema_parity.py`.

// ---------- top-level event payloads ----------

export interface SessionStartEvent {
  session_id: string;
  occurred_at: string;
  extension_version: string;
  engine_version: string;
  platform: string;
  node_version?: string;
  python_version?: string;
}

export interface SessionEndEvent {
  session_id: string;
  occurred_at: string;
}

export interface AnalysisCompletedEvent {
  session_id: string;
  occurred_at: string;
  report_fingerprint: string;
  dataset_fingerprint: string;
  profile_fingerprint: string;
  started_at: string;
  completed_at: string;
  duration_ms: number;
  trigger: string;
  input_source: string;
  cache_outcome: string;
  score: number;
  grade: string;
  ingredients_total: number;
  ingredients_matched: number;
  ingredients_fuzzy: number;
  ingredients_unmatched: number;
  coverage: number;
  nova_estimate?: number;
  spawn_latency_ms?: number;
  engine_latency_ms?: number;
  llm_status: string;
  llm_latency_ms?: number;
  alert_count: number;
  highest_alert_level?: string;
  breakdown: ScoreBreakdownRow[];
  lineage: IngredientLineageRow[];
  alerts: AlertRow[];
  dataset_snapshot?: DatasetSnapshot;
  profile_snapshot: ProfileSnapshot;
}

export interface UiEvent {
  session_id: string;
  occurred_at: string;
  event_type: string;
  report_fingerprint?: string;
  payload?: string;
}

export interface CollectorHealthEvent {
  session_id: string;
  window_started_at: string;
  window_ended_at: string;
  events_enqueued: number;
  events_flushed: number;
  events_dropped: number;
  flush_errors: number;
}

// ---------- nested rows and snapshots ----------

export interface ScoreBreakdownRow {
  component_key: string;
  points: number;
  max_magnitude: number;
  cap_reached: boolean;
  reason_count: number;
}

export interface IngredientLineageRow {
  ingredient_path: string;
  raw_text_hash: string;
  raw_text?: string;
  normalized_text?: string;
  conjunction_split: boolean;
  status: string;
  method?: string;
  confidence?: number;
  entry_id?: string;
  entry_source?: string;
  nova?: number;
  flags?: string[];
  estimated_share?: number;
  nearest_candidate_entry_id?: string;
  nearest_candidate_distance?: number;
}

export interface AlertRow {
  alert_id: string;
  level: string;
}

export interface DatasetEntrySnapshot {
  entry_id: string;
  canonical_name: string;
  category?: string;
  nova?: number;
  flags: string[];
  source: string;
  is_heuristic_nova: boolean;
}

export interface DatasetSnapshot {
  dataset_fingerprint: string;
  dataset_version: string;
  built_at: string;
  ingredient_count: number;
  additive_count: number;
  heuristic_nova_count: number;
  source_mix: string;
  entries: DatasetEntrySnapshot[];
}

export interface ProfileSnapshot {
  profile_fingerprint: string;
  strictness: string;
  prefer_minimally_processed: boolean;
  flag_added_sugars: boolean;
  dairy_free_focus: boolean;
  match_threshold: number;
  locale: string;
  seen_first_at: string;
}

// ---------- discriminated union ----------

export type TelemetryEvent =
  | ({ type: "session_start" } & SessionStartEvent)
  | ({ type: "session_end" } & SessionEndEvent)
  | ({ type: "analysis_completed" } & AnalysisCompletedEvent)
  | ({ type: "ui_event" } & UiEvent)
  | ({ type: "collector_health" } & CollectorHealthEvent);

export const TOP_LEVEL_EVENTS = [
  "session_start",
  "session_end",
  "analysis_completed",
  "ui_event",
  "collector_health",
] as const;

// ---------- canonical schema (JSON-parseable; keep in sync with events.py) ----------

export const CATALOG = {
  "session_start": {
    "session_id":        {"type": "string",  "optional": false},
    "occurred_at":       {"type": "string",  "optional": false},
    "extension_version": {"type": "string",  "optional": false},
    "engine_version":    {"type": "string",  "optional": false},
    "platform":          {"type": "string",  "optional": false},
    "node_version":      {"type": "string",  "optional": true},
    "python_version":    {"type": "string",  "optional": true}
  },
  "session_end": {
    "session_id":  {"type": "string", "optional": false},
    "occurred_at": {"type": "string", "optional": false}
  },
  "analysis_completed": {
    "session_id":            {"type": "string",  "optional": false},
    "occurred_at":           {"type": "string",  "optional": false},
    "report_fingerprint":    {"type": "string",  "optional": false},
    "dataset_fingerprint":   {"type": "string",  "optional": false},
    "profile_fingerprint":   {"type": "string",  "optional": false},
    "started_at":            {"type": "string",  "optional": false},
    "completed_at":          {"type": "string",  "optional": false},
    "duration_ms":           {"type": "integer", "optional": false},
    "trigger":               {"type": "string",  "optional": false},
    "input_source":          {"type": "string",  "optional": false},
    "cache_outcome":         {"type": "string",  "optional": false},
    "score":                 {"type": "integer", "optional": false},
    "grade":                 {"type": "string",  "optional": false},
    "ingredients_total":     {"type": "integer", "optional": false},
    "ingredients_matched":   {"type": "integer", "optional": false},
    "ingredients_fuzzy":     {"type": "integer", "optional": false},
    "ingredients_unmatched": {"type": "integer", "optional": false},
    "coverage":              {"type": "number",  "optional": false},
    "nova_estimate":         {"type": "integer", "optional": true},
    "spawn_latency_ms":      {"type": "integer", "optional": true},
    "engine_latency_ms":     {"type": "integer", "optional": true},
    "llm_status":            {"type": "string",  "optional": false},
    "llm_latency_ms":        {"type": "integer", "optional": true},
    "alert_count":           {"type": "integer", "optional": false},
    "highest_alert_level":   {"type": "string",  "optional": true},
    "breakdown":             {"type": "array:score_breakdown_row",    "optional": false},
    "lineage":               {"type": "array:ingredient_lineage_row", "optional": false},
    "alerts":                {"type": "array:alert_row",              "optional": false},
    "dataset_snapshot":      {"type": "object:dataset_snapshot",      "optional": true},
    "profile_snapshot":      {"type": "object:profile_snapshot",      "optional": false}
  },
  "ui_event": {
    "session_id":         {"type": "string", "optional": false},
    "occurred_at":        {"type": "string", "optional": false},
    "event_type":         {"type": "string", "optional": false},
    "report_fingerprint": {"type": "string", "optional": true},
    "payload":            {"type": "string", "optional": true}
  },
  "collector_health": {
    "session_id":        {"type": "string",  "optional": false},
    "window_started_at": {"type": "string",  "optional": false},
    "window_ended_at":   {"type": "string",  "optional": false},
    "events_enqueued":   {"type": "integer", "optional": false},
    "events_flushed":    {"type": "integer", "optional": false},
    "events_dropped":    {"type": "integer", "optional": false},
    "flush_errors":      {"type": "integer", "optional": false}
  },
  "score_breakdown_row": {
    "component_key": {"type": "string",  "optional": false},
    "points":        {"type": "number",  "optional": false},
    "max_magnitude": {"type": "number",  "optional": false},
    "cap_reached":   {"type": "boolean", "optional": false},
    "reason_count":  {"type": "integer", "optional": false}
  },
  "ingredient_lineage_row": {
    "ingredient_path":            {"type": "string",       "optional": false},
    "raw_text_hash":              {"type": "string",       "optional": false},
    "raw_text":                   {"type": "string",       "optional": true},
    "normalized_text":            {"type": "string",       "optional": true},
    "conjunction_split":          {"type": "boolean",      "optional": false},
    "status":                     {"type": "string",       "optional": false},
    "method":                     {"type": "string",       "optional": true},
    "confidence":                 {"type": "number",       "optional": true},
    "entry_id":                   {"type": "string",       "optional": true},
    "entry_source":               {"type": "string",       "optional": true},
    "nova":                       {"type": "integer",      "optional": true},
    "flags":                      {"type": "array:string", "optional": true},
    "estimated_share":            {"type": "number",       "optional": true},
    "nearest_candidate_entry_id": {"type": "string",       "optional": true},
    "nearest_candidate_distance": {"type": "number",       "optional": true}
  },
  "alert_row": {
    "alert_id": {"type": "string", "optional": false},
    "level":    {"type": "string", "optional": false}
  },
  "dataset_snapshot": {
    "dataset_fingerprint":  {"type": "string",                       "optional": false},
    "dataset_version":      {"type": "string",                       "optional": false},
    "built_at":             {"type": "string",                       "optional": false},
    "ingredient_count":     {"type": "integer",                      "optional": false},
    "additive_count":       {"type": "integer",                      "optional": false},
    "heuristic_nova_count": {"type": "integer",                      "optional": false},
    "source_mix":           {"type": "string",                       "optional": false},
    "entries":              {"type": "array:dataset_entry_snapshot", "optional": false}
  },
  "dataset_entry_snapshot": {
    "entry_id":          {"type": "string",       "optional": false},
    "canonical_name":    {"type": "string",       "optional": false},
    "category":          {"type": "string",       "optional": true},
    "nova":              {"type": "integer",      "optional": true},
    "flags":             {"type": "array:string", "optional": false},
    "source":            {"type": "string",       "optional": false},
    "is_heuristic_nova": {"type": "boolean",      "optional": false}
  },
  "profile_snapshot": {
    "profile_fingerprint":        {"type": "string",  "optional": false},
    "strictness":                 {"type": "string",  "optional": false},
    "prefer_minimally_processed": {"type": "boolean", "optional": false},
    "flag_added_sugars":          {"type": "boolean", "optional": false},
    "dairy_free_focus":           {"type": "boolean", "optional": false},
    "match_threshold":            {"type": "number",  "optional": false},
    "locale":                     {"type": "string",  "optional": false},
    "seen_first_at":              {"type": "string",  "optional": false}
  }
} as const;
