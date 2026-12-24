-- Telemetry schema v1.
-- The `meta` table is bootstrapped by store.py before this script runs, so
-- this file only contains fact + dim tables, indexes and BI views.

-- ------------------------------------------------------------------
-- Dimensions
-- ------------------------------------------------------------------

CREATE TABLE dim_session (
  session_id         TEXT PRIMARY KEY,
  started_at         TEXT NOT NULL,
  ended_at           TEXT,
  extension_version  TEXT NOT NULL,
  engine_version     TEXT NOT NULL,
  platform           TEXT NOT NULL,
  node_version       TEXT,
  python_version     TEXT
);

CREATE TABLE dim_dataset (
  dataset_fingerprint   TEXT PRIMARY KEY,
  dataset_version       TEXT NOT NULL,
  built_at              TEXT NOT NULL,
  ingredient_count      INTEGER NOT NULL,
  additive_count        INTEGER NOT NULL,
  heuristic_nova_count  INTEGER NOT NULL,
  source_mix            TEXT NOT NULL
);

CREATE TABLE dim_dataset_entry (
  dataset_fingerprint  TEXT NOT NULL,
  entry_id             TEXT NOT NULL,
  canonical_name       TEXT NOT NULL,
  category             TEXT,
  nova                 INTEGER,
  flags                TEXT NOT NULL,
  source               TEXT NOT NULL,
  is_heuristic_nova    INTEGER NOT NULL,
  PRIMARY KEY (dataset_fingerprint, entry_id),
  FOREIGN KEY (dataset_fingerprint) REFERENCES dim_dataset(dataset_fingerprint)
);

CREATE TABLE dim_health_profile (
  profile_fingerprint         TEXT PRIMARY KEY,
  strictness                  TEXT NOT NULL,
  prefer_minimally_processed  INTEGER NOT NULL,
  flag_added_sugars           INTEGER NOT NULL,
  dairy_free_focus            INTEGER NOT NULL,
  match_threshold             REAL NOT NULL,
  locale                      TEXT NOT NULL,
  seen_first_at               TEXT NOT NULL
);

-- ------------------------------------------------------------------
-- Facts
-- ------------------------------------------------------------------

CREATE TABLE fact_analysis (
  report_fingerprint     TEXT PRIMARY KEY,
  session_id             TEXT NOT NULL,
  started_at             TEXT NOT NULL,
  completed_at           TEXT NOT NULL,
  duration_ms            INTEGER NOT NULL,
  dataset_fingerprint    TEXT NOT NULL,
  profile_fingerprint    TEXT NOT NULL,
  trigger                TEXT NOT NULL,
  input_source           TEXT NOT NULL,
  cache_outcome          TEXT NOT NULL,
  llm_status             TEXT NOT NULL,
  llm_latency_ms         INTEGER,
  score                  INTEGER NOT NULL,
  grade                  TEXT NOT NULL,
  ingredients_total      INTEGER NOT NULL,
  ingredients_matched    INTEGER NOT NULL,
  ingredients_fuzzy      INTEGER NOT NULL,
  ingredients_unmatched  INTEGER NOT NULL,
  coverage               REAL NOT NULL,
  nova_estimate          INTEGER,
  spawn_latency_ms       INTEGER,
  engine_latency_ms      INTEGER,
  alert_count            INTEGER NOT NULL,
  highest_alert_level    TEXT,
  FOREIGN KEY (session_id)          REFERENCES dim_session(session_id),
  FOREIGN KEY (dataset_fingerprint) REFERENCES dim_dataset(dataset_fingerprint),
  FOREIGN KEY (profile_fingerprint) REFERENCES dim_health_profile(profile_fingerprint)
);

CREATE TABLE fact_score_breakdown (
  report_fingerprint  TEXT NOT NULL,
  component_key       TEXT NOT NULL,
  points              REAL NOT NULL,
  max_magnitude       REAL NOT NULL,
  cap_reached         INTEGER NOT NULL,
  reason_count        INTEGER NOT NULL,
  PRIMARY KEY (report_fingerprint, component_key),
  FOREIGN KEY (report_fingerprint) REFERENCES fact_analysis(report_fingerprint) ON DELETE CASCADE
);

CREATE TABLE fact_ingredient_lineage (
  report_fingerprint         TEXT NOT NULL,
  ingredient_path            TEXT NOT NULL,
  raw_text_hash              TEXT NOT NULL,
  raw_text                   TEXT,
  normalized_text            TEXT,
  conjunction_split          INTEGER NOT NULL,
  status                     TEXT NOT NULL,
  method                     TEXT,
  confidence                 REAL,
  dataset_fingerprint        TEXT NOT NULL,
  entry_id                   TEXT,
  entry_source               TEXT,
  nova                       INTEGER,
  flags                      TEXT,
  estimated_share            REAL,
  nearest_candidate_entry_id TEXT,
  nearest_candidate_distance REAL,
  PRIMARY KEY (report_fingerprint, ingredient_path),
  FOREIGN KEY (report_fingerprint) REFERENCES fact_analysis(report_fingerprint) ON DELETE CASCADE,
  FOREIGN KEY (dataset_fingerprint, entry_id)
      REFERENCES dim_dataset_entry(dataset_fingerprint, entry_id)
);

CREATE TABLE fact_alert (
  report_fingerprint  TEXT NOT NULL,
  alert_id            TEXT NOT NULL,
  level               TEXT NOT NULL,
  PRIMARY KEY (report_fingerprint, alert_id),
  FOREIGN KEY (report_fingerprint) REFERENCES fact_analysis(report_fingerprint) ON DELETE CASCADE
);

CREATE TABLE fact_ui_event (
  session_id           TEXT NOT NULL,
  occurred_at          TEXT NOT NULL,
  event_type           TEXT NOT NULL,
  report_fingerprint   TEXT,
  payload              TEXT,
  FOREIGN KEY (session_id) REFERENCES dim_session(session_id)
);

CREATE TABLE fact_collector_health (
  session_id         TEXT NOT NULL,
  window_started_at  TEXT NOT NULL,
  window_ended_at    TEXT NOT NULL,
  events_enqueued    INTEGER NOT NULL,
  events_flushed     INTEGER NOT NULL,
  events_dropped     INTEGER NOT NULL,
  flush_errors       INTEGER NOT NULL,
  PRIMARY KEY (session_id, window_started_at)
);

-- ------------------------------------------------------------------
-- Indexes
-- ------------------------------------------------------------------

CREATE INDEX idx_analysis_completed    ON fact_analysis(completed_at);
CREATE INDEX idx_analysis_dataset      ON fact_analysis(dataset_fingerprint);
CREATE INDEX idx_analysis_session      ON fact_analysis(session_id, completed_at);
CREATE INDEX idx_lineage_status        ON fact_ingredient_lineage(status);
CREATE INDEX idx_lineage_source        ON fact_ingredient_lineage(entry_source);
CREATE INDEX idx_lineage_hash          ON fact_ingredient_lineage(raw_text_hash);
CREATE INDEX idx_lineage_dataset_entry ON fact_ingredient_lineage(dataset_fingerprint, entry_id);
CREATE INDEX idx_ui_session_time       ON fact_ui_event(session_id, occurred_at);

-- ------------------------------------------------------------------
-- BI views: stable contract for the dashboard and DuckDB consumers.
-- ------------------------------------------------------------------

CREATE VIEW v_bi_operational AS
SELECT
  substr(completed_at, 1, 10)                                            AS day,
  COUNT(*)                                                               AS analyses,
  1.0 * SUM(CASE WHEN cache_outcome = 'hit' THEN 1 ELSE 0 END) / COUNT(*) AS cache_hit_rate,
  AVG(duration_ms)                                                       AS avg_duration_ms,
  AVG(spawn_latency_ms)                                                  AS avg_spawn_ms,
  AVG(engine_latency_ms)                                                 AS avg_engine_ms,
  SUM(CASE WHEN llm_status = 'ok'      THEN 1 ELSE 0 END)                AS llm_ok,
  SUM(CASE WHEN llm_status = 'timeout' THEN 1 ELSE 0 END)                AS llm_timeouts,
  SUM(CASE WHEN llm_status = 'error'   THEN 1 ELSE 0 END)                AS llm_errors
FROM fact_analysis
GROUP BY day;

CREATE VIEW v_bi_coverage AS
SELECT
  substr(a.completed_at, 1, 10)      AS day,
  a.dataset_fingerprint,
  d.dataset_version,
  AVG(a.coverage)                    AS avg_coverage,
  SUM(a.ingredients_unmatched)       AS unmatched_total,
  SUM(a.ingredients_total)           AS ingredients_total
FROM fact_analysis a
JOIN dim_dataset d USING (dataset_fingerprint)
GROUP BY day, a.dataset_fingerprint, d.dataset_version;

CREATE VIEW v_bi_unmatched_hotlist AS
SELECT
  raw_text_hash,
  MAX(raw_text)                       AS sample_raw_text,
  COUNT(*)                            AS occurrences,
  AVG(nearest_candidate_distance)     AS avg_nearest_distance,
  MAX(nearest_candidate_entry_id)     AS nearest_candidate_sample
FROM fact_ingredient_lineage
WHERE status = 'UNMATCHED'
GROUP BY raw_text_hash
ORDER BY occurrences DESC;

CREATE VIEW v_bi_lineage_flow AS
SELECT
  COALESCE(entry_source, 'none') AS source,
  COALESCE(method,       'none') AS method,
  status,
  COUNT(*)                       AS n
FROM fact_ingredient_lineage
GROUP BY source, method, status;

CREATE VIEW v_bi_score_components AS
SELECT
  component_key,
  COUNT(*)                                                         AS n_analyses,
  AVG(points)                                                      AS avg_points,
  1.0 * SUM(CASE WHEN cap_reached = 1 THEN 1 ELSE 0 END) / COUNT(*) AS cap_hit_rate,
  AVG(reason_count)                                                AS avg_reasons
FROM fact_score_breakdown
GROUP BY component_key;

CREATE VIEW v_bi_dataset_quality AS
SELECT
  d.dataset_fingerprint,
  d.dataset_version,
  d.built_at,
  d.ingredient_count,
  d.additive_count,
  d.heuristic_nova_count,
  1.0 * d.heuristic_nova_count / NULLIF(d.ingredient_count, 0) AS heuristic_nova_ratio,
  (SELECT COUNT(*) FROM fact_analysis a WHERE a.dataset_fingerprint = d.dataset_fingerprint) AS times_used
FROM dim_dataset d;
