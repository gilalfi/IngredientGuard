"""SQL writer: translate telemetry events into dim/fact rows.

Design notes
------------
* Each event is persisted in its own implicit transaction. If one event
  fails (bad shape, FK violation, bug in the sidecar), the next event is
  still delivered — one broken row must not stop the stream.
* `dim_dataset_entry` upserts always happen *before* the matching
  `fact_ingredient_lineage` inserts, as the composite FK requires. NULL
  `entry_id` rows (UNMATCHED) skip the FK lookup entirely by SQLite's
  MATCH SIMPLE semantics (Step 2 pins this).
* Facts that race ahead of their session/dataset arrive first because the
  collector batches aren't strictly ordered across sessions. We insert a
  minimal stub `dim_session` / `dim_dataset` row via `INSERT OR IGNORE`
  when needed; the real row backfills via UPSERT when `session_start` /
  `dataset_snapshot` land.
* Fact PKs use `INSERT OR IGNORE` so a duplicate event (retry, replay)
  is silently idempotent instead of raising.
"""
from __future__ import annotations

import json
import sqlite3
import sys


class SqlWriter:
    """Callable sink that persists a batch of events to the telemetry store."""

    def __init__(self, conn: sqlite3.Connection, *, logger=None) -> None:
        self.conn = conn
        self._log = logger or (lambda msg: sys.stderr.write(msg + "\n"))

    def __call__(self, batch: list[dict]) -> None:
        for event in batch:
            try:
                self._dispatch(event)
                self.conn.commit()
            except Exception as exc:  # noqa: BLE001 — sidecar must never crash on bad events
                self.conn.rollback()
                self._log(f"telemetry sidecar: dropped event: {exc}")

    # ---- dispatch ----

    def _dispatch(self, event: dict) -> None:
        kind = event.get("type")
        if kind == "session_start":
            self._write_session_start(event)
        elif kind == "session_end":
            self._write_session_end(event)
        elif kind == "analysis_completed":
            self._write_analysis_completed(event)
        elif kind == "ui_event":
            self._write_ui_event(event)
        elif kind == "collector_health":
            self._write_collector_health(event)
        # Unknown types are silently ignored (forward-compatibility).

    # ---- writers ----

    def _write_session_start(self, e: dict) -> None:
        self.conn.execute(
            """
            INSERT INTO dim_session
                (session_id, started_at, extension_version, engine_version, platform, node_version, python_version)
            VALUES (:session_id, :occurred_at, :extension_version, :engine_version, :platform, :node_version, :python_version)
            ON CONFLICT(session_id) DO UPDATE SET
                started_at = excluded.started_at,
                extension_version = excluded.extension_version,
                engine_version = excluded.engine_version,
                platform = excluded.platform,
                node_version = COALESCE(excluded.node_version, dim_session.node_version),
                python_version = COALESCE(excluded.python_version, dim_session.python_version)
            """,
            {
                "session_id": e["session_id"],
                "occurred_at": e["occurred_at"],
                "extension_version": e["extension_version"],
                "engine_version": e["engine_version"],
                "platform": e["platform"],
                "node_version": e.get("node_version"),
                "python_version": e.get("python_version"),
            },
        )

    def _write_session_end(self, e: dict) -> None:
        self.conn.execute(
            """
            INSERT INTO dim_session (session_id, started_at, ended_at, extension_version, engine_version, platform)
            VALUES (:session_id, :occurred_at, :occurred_at, 'unknown', 'unknown', 'unknown')
            ON CONFLICT(session_id) DO UPDATE SET ended_at = excluded.ended_at
            """,
            {"session_id": e["session_id"], "occurred_at": e["occurred_at"]},
        )

    def _write_analysis_completed(self, e: dict) -> None:
        self._stub_session(e["session_id"], e["occurred_at"])

        profile = e.get("profile_snapshot")
        if profile:
            self.conn.execute(
                """
                INSERT INTO dim_health_profile
                    (profile_fingerprint, strictness, prefer_minimally_processed, flag_added_sugars,
                     dairy_free_focus, match_threshold, locale, seen_first_at)
                VALUES (:profile_fingerprint, :strictness, :prefer_minimally_processed, :flag_added_sugars,
                        :dairy_free_focus, :match_threshold, :locale, :seen_first_at)
                ON CONFLICT(profile_fingerprint) DO NOTHING
                """,
                {
                    "profile_fingerprint": profile["profile_fingerprint"],
                    "strictness": profile["strictness"],
                    "prefer_minimally_processed": 1 if profile["prefer_minimally_processed"] else 0,
                    "flag_added_sugars": 1 if profile["flag_added_sugars"] else 0,
                    "dairy_free_focus": 1 if profile["dairy_free_focus"] else 0,
                    "match_threshold": profile["match_threshold"],
                    "locale": profile["locale"],
                    "seen_first_at": profile["seen_first_at"],
                },
            )

        snapshot = e.get("dataset_snapshot")
        if snapshot:
            self._upsert_dataset_snapshot(snapshot)
        else:
            # Ensure dim_dataset FK target exists for fact_analysis.
            self.conn.execute(
                """
                INSERT OR IGNORE INTO dim_dataset
                    (dataset_fingerprint, dataset_version, built_at,
                     ingredient_count, additive_count, heuristic_nova_count, source_mix)
                VALUES (?, 'unknown', ?, 0, 0, 0, '{}')
                """,
                (e["dataset_fingerprint"], e["occurred_at"]),
            )

        self.conn.execute(
            """
            INSERT OR IGNORE INTO fact_analysis (
                report_fingerprint, session_id, started_at, completed_at, duration_ms,
                dataset_fingerprint, profile_fingerprint, trigger, input_source, cache_outcome,
                llm_status, llm_latency_ms, score, grade, ingredients_total, ingredients_matched,
                ingredients_fuzzy, ingredients_unmatched, coverage, nova_estimate,
                spawn_latency_ms, engine_latency_ms, alert_count, highest_alert_level
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                e["report_fingerprint"], e["session_id"], e["started_at"], e["completed_at"], e["duration_ms"],
                e["dataset_fingerprint"], e["profile_fingerprint"], e["trigger"], e["input_source"], e["cache_outcome"],
                e["llm_status"], e.get("llm_latency_ms"), e["score"], e["grade"], e["ingredients_total"], e["ingredients_matched"],
                e["ingredients_fuzzy"], e["ingredients_unmatched"], e["coverage"], e.get("nova_estimate"),
                e.get("spawn_latency_ms"), e.get("engine_latency_ms"), e["alert_count"], e.get("highest_alert_level"),
            ),
        )

        for row in e.get("breakdown", []):
            self.conn.execute(
                """
                INSERT OR IGNORE INTO fact_score_breakdown
                    (report_fingerprint, component_key, points, max_magnitude, cap_reached, reason_count)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    e["report_fingerprint"], row["component_key"], row["points"],
                    row["max_magnitude"], 1 if row["cap_reached"] else 0, row["reason_count"],
                ),
            )

        for row in e.get("lineage", []):
            self.conn.execute(
                """
                INSERT OR IGNORE INTO fact_ingredient_lineage (
                    report_fingerprint, ingredient_path, raw_text_hash, raw_text, normalized_text,
                    conjunction_split, status, method, confidence, dataset_fingerprint, entry_id,
                    entry_source, nova, flags, estimated_share, nearest_candidate_entry_id, nearest_candidate_distance
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    e["report_fingerprint"], row["ingredient_path"], row["raw_text_hash"],
                    row.get("raw_text"), row.get("normalized_text"),
                    1 if row["conjunction_split"] else 0, row["status"], row.get("method"), row.get("confidence"),
                    e["dataset_fingerprint"], row.get("entry_id"),
                    row.get("entry_source"), row.get("nova"),
                    json.dumps(row["flags"]) if row.get("flags") is not None else None,
                    row.get("estimated_share"), row.get("nearest_candidate_entry_id"), row.get("nearest_candidate_distance"),
                ),
            )

        for row in e.get("alerts", []):
            self.conn.execute(
                "INSERT OR IGNORE INTO fact_alert (report_fingerprint, alert_id, level) VALUES (?, ?, ?)",
                (e["report_fingerprint"], row["alert_id"], row["level"]),
            )

    def _write_ui_event(self, e: dict) -> None:
        self._stub_session(e["session_id"], e["occurred_at"])
        self.conn.execute(
            """
            INSERT INTO fact_ui_event (session_id, occurred_at, event_type, report_fingerprint, payload)
            VALUES (?, ?, ?, ?, ?)
            """,
            (e["session_id"], e["occurred_at"], e["event_type"], e.get("report_fingerprint"), e.get("payload")),
        )

    def _write_collector_health(self, e: dict) -> None:
        self._stub_session(e["session_id"], e["window_started_at"])
        self.conn.execute(
            """
            INSERT INTO fact_collector_health
                (session_id, window_started_at, window_ended_at,
                 events_enqueued, events_flushed, events_dropped, flush_errors)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(session_id, window_started_at) DO UPDATE SET
                window_ended_at = excluded.window_ended_at,
                events_enqueued = excluded.events_enqueued,
                events_flushed = excluded.events_flushed,
                events_dropped = excluded.events_dropped,
                flush_errors = excluded.flush_errors
            """,
            (
                e["session_id"], e["window_started_at"], e["window_ended_at"],
                e["events_enqueued"], e["events_flushed"], e["events_dropped"], e["flush_errors"],
            ),
        )

    # ---- helpers ----

    def _stub_session(self, session_id: str, started_at: str) -> None:
        self.conn.execute(
            """
            INSERT OR IGNORE INTO dim_session
                (session_id, started_at, extension_version, engine_version, platform)
            VALUES (?, ?, 'unknown', 'unknown', 'unknown')
            """,
            (session_id, started_at),
        )

    def _upsert_dataset_snapshot(self, snapshot: dict) -> None:
        self.conn.execute(
            """
            INSERT INTO dim_dataset
                (dataset_fingerprint, dataset_version, built_at,
                 ingredient_count, additive_count, heuristic_nova_count, source_mix)
            VALUES (:dataset_fingerprint, :dataset_version, :built_at,
                    :ingredient_count, :additive_count, :heuristic_nova_count, :source_mix)
            ON CONFLICT(dataset_fingerprint) DO UPDATE SET
                dataset_version = excluded.dataset_version,
                built_at = excluded.built_at,
                ingredient_count = excluded.ingredient_count,
                additive_count = excluded.additive_count,
                heuristic_nova_count = excluded.heuristic_nova_count,
                source_mix = excluded.source_mix
            """,
            {
                "dataset_fingerprint": snapshot["dataset_fingerprint"],
                "dataset_version": snapshot["dataset_version"],
                "built_at": snapshot["built_at"],
                "ingredient_count": snapshot["ingredient_count"],
                "additive_count": snapshot["additive_count"],
                "heuristic_nova_count": snapshot["heuristic_nova_count"],
                "source_mix": snapshot["source_mix"],
            },
        )
        for entry in snapshot.get("entries", []):
            self.conn.execute(
                """
                INSERT INTO dim_dataset_entry
                    (dataset_fingerprint, entry_id, canonical_name, category, nova, flags, source, is_heuristic_nova)
                VALUES (:dataset_fingerprint, :entry_id, :canonical_name, :category, :nova, :flags, :source, :is_heuristic_nova)
                ON CONFLICT(dataset_fingerprint, entry_id) DO UPDATE SET
                    canonical_name = excluded.canonical_name,
                    category = excluded.category,
                    nova = excluded.nova,
                    flags = excluded.flags,
                    source = excluded.source,
                    is_heuristic_nova = excluded.is_heuristic_nova
                """,
                {
                    "dataset_fingerprint": snapshot["dataset_fingerprint"],
                    "entry_id": entry["entry_id"],
                    "canonical_name": entry["canonical_name"],
                    "category": entry.get("category"),
                    "nova": entry.get("nova"),
                    "flags": json.dumps(entry.get("flags", [])),
                    "source": entry["source"],
                    "is_heuristic_nova": 1 if entry["is_heuristic_nova"] else 0,
                },
            )
