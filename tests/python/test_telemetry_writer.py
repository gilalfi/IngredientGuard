"""SqlWriter end-to-end: events in -> rows in the right tables."""
from __future__ import annotations

import json

import pytest

from ingredientguard.telemetry.store import open_store
from ingredientguard.telemetry.writer import SqlWriter


@pytest.fixture
def conn(tmp_path):
    con = open_store(tmp_path / "t.sqlite")
    try:
        yield con
    finally:
        con.close()


def _session_start(**overrides):
    event = {
        "type": "session_start",
        "session_id": "01SESSION",
        "occurred_at": "2026-12-01T00:00:00.000Z",
        "extension_version": "0.1.0",
        "engine_version": "0.1.0",
        "platform": "linux",
        "node_version": "v22",
        "python_version": "3.10.7",
    }
    event.update(overrides)
    return event


def _analysis(**overrides):
    base = {
        "type": "analysis_completed",
        "session_id": "01SESSION",
        "occurred_at": "2026-12-01T00:00:01.000Z",
        "report_fingerprint": "sha256-report",
        "dataset_fingerprint": "sha256-dataset",
        "profile_fingerprint": "sha256-profile",
        "started_at": "2026-12-01T00:00:00.500Z",
        "completed_at": "2026-12-01T00:00:01.000Z",
        "duration_ms": 500,
        "trigger": "palette",
        "input_source": "paste",
        "cache_outcome": "miss",
        "score": 42,
        "grade": "D",
        "ingredients_total": 3,
        "ingredients_matched": 2,
        "ingredients_fuzzy": 0,
        "ingredients_unmatched": 1,
        "coverage": 0.666,
        "nova_estimate": 4,
        "spawn_latency_ms": 10,
        "engine_latency_ms": 450,
        "llm_status": "disabled",
        "llm_latency_ms": None,
        "alert_count": 1,
        "highest_alert_level": "high",
        "breakdown": [
            {"component_key": "added_sugars", "points": -25.0, "max_magnitude": 25.0, "cap_reached": True, "reason_count": 2},
        ],
        "lineage": [
            {
                "ingredient_path": "1",
                "raw_text_hash": "hash-sugar",
                "conjunction_split": False,
                "status": "MATCHED",
                "method": "exact",
                "confidence": 1.0,
                "entry_id": "ig:sugar",
                "entry_source": "curated",
                "nova": 2,
                "flags": ["added_sugar"],
                "estimated_share": 0.5,
            },
            {
                "ingredient_path": "2",
                "raw_text_hash": "hash-unknown",
                "conjunction_split": False,
                "status": "UNMATCHED",
                "estimated_share": 0.3,
                "nearest_candidate_entry_id": "ig:sugar",
                "nearest_candidate_distance": 0.4,
            },
        ],
        "alerts": [{"alert_id": "sugar_fat_dominant", "level": "high"}],
        "profile_snapshot": {
            "profile_fingerprint": "sha256-profile",
            "strictness": "balanced",
            "prefer_minimally_processed": True,
            "flag_added_sugars": True,
            "dairy_free_focus": False,
            "match_threshold": 0.86,
            "locale": "en",
            "seen_first_at": "2026-12-01T00:00:01.000Z",
        },
        "dataset_snapshot": {
            "dataset_fingerprint": "sha256-dataset",
            "dataset_version": "sample",
            "built_at": "2026-11-01T00:00:00Z",
            "ingredient_count": 10,
            "additive_count": 2,
            "heuristic_nova_count": 1,
            "source_mix": '{"curated":10}',
            "entries": [
                {
                    "entry_id": "ig:sugar",
                    "canonical_name": "sugar",
                    "category": "sweetener",
                    "nova": 2,
                    "flags": ["added_sugar"],
                    "source": "curated",
                    "is_heuristic_nova": False,
                },
            ],
        },
    }
    base.update(overrides)
    return base


# ---------- happy path ----------


def test_writes_session_start_upserts_dim_session(conn):
    SqlWriter(conn)([_session_start()])
    row = conn.execute("SELECT * FROM dim_session WHERE session_id='01SESSION'").fetchone()
    assert row["extension_version"] == "0.1.0"
    assert row["platform"] == "linux"
    # second write updates the row in place, not duplicates
    SqlWriter(conn)([_session_start(platform="win32")])
    rows = conn.execute("SELECT platform FROM dim_session").fetchall()
    assert [r["platform"] for r in rows] == ["win32"]


def test_analysis_completed_materialises_dims_and_facts_in_order(conn):
    SqlWriter(conn)([_session_start(), _analysis()])
    # dim_dataset_entry must land before fact_ingredient_lineage otherwise
    # the composite FK would reject the matched row.
    assert conn.execute(
        "SELECT COUNT(*) FROM dim_dataset_entry WHERE entry_id='ig:sugar'"
    ).fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM fact_analysis").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM fact_ingredient_lineage").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM fact_score_breakdown").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM fact_alert").fetchone()[0] == 1


def test_unmatched_row_retains_null_entry_id(conn):
    SqlWriter(conn)([_analysis()])
    row = conn.execute(
        "SELECT entry_id, nearest_candidate_entry_id FROM fact_ingredient_lineage WHERE ingredient_path='2'"
    ).fetchone()
    assert row["entry_id"] is None
    assert row["nearest_candidate_entry_id"] == "ig:sugar"


def test_fact_analysis_is_idempotent_on_duplicate_fingerprint(conn):
    writer = SqlWriter(conn)
    writer([_analysis()])
    writer([_analysis()])  # same report_fingerprint
    assert conn.execute("SELECT COUNT(*) FROM fact_analysis").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM fact_ingredient_lineage").fetchone()[0] == 2


def test_flags_json_round_trip(conn):
    SqlWriter(conn)([_analysis()])
    row = conn.execute(
        "SELECT flags FROM fact_ingredient_lineage WHERE ingredient_path='1'"
    ).fetchone()
    assert json.loads(row["flags"]) == ["added_sugar"]


# ---------- stub-session path ----------


def test_analysis_without_prior_session_start_stubs_session(conn):
    SqlWriter(conn)([_analysis()])
    row = conn.execute("SELECT extension_version FROM dim_session").fetchone()
    assert row["extension_version"] == "unknown"
    # When session_start arrives later it backfills via UPSERT.
    SqlWriter(conn)([_session_start()])
    row = conn.execute("SELECT extension_version FROM dim_session").fetchone()
    assert row["extension_version"] == "0.1.0"


def test_analysis_without_dataset_snapshot_stubs_dim_dataset(conn):
    event = _analysis()
    event.pop("dataset_snapshot")
    # Drop the matched lineage row so the FK to dim_dataset_entry isn't tested
    # (the snapshot was carrying the entry); only the UNMATCHED row remains.
    event["lineage"] = [row for row in event["lineage"] if row["status"] == "UNMATCHED"]
    SqlWriter(conn)([event])
    row = conn.execute("SELECT dataset_version FROM dim_dataset").fetchone()
    assert row is not None
    assert row["dataset_version"] == "unknown"
    assert conn.execute("SELECT COUNT(*) FROM fact_analysis").fetchone()[0] == 1


# ---------- ui + collector_health ----------


def test_ui_event_inserts_and_stubs_session(conn):
    SqlWriter(conn)([
        {
            "type": "ui_event",
            "session_id": "01OTHER",
            "occurred_at": "2026-12-01T00:00:05.000Z",
            "event_type": "webview_open",
            "report_fingerprint": None,
            "payload": None,
        }
    ])
    assert conn.execute("SELECT COUNT(*) FROM fact_ui_event").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM dim_session WHERE session_id='01OTHER'").fetchone()[0] == 1


def test_collector_health_upsert_overwrites_same_window(conn):
    writer = SqlWriter(conn)
    base = {
        "type": "collector_health",
        "session_id": "01SESSION",
        "window_started_at": "2026-12-01T00:00:00Z",
        "window_ended_at": "2026-12-01T00:01:00Z",
        "events_enqueued": 10, "events_flushed": 9, "events_dropped": 1, "flush_errors": 0,
    }
    writer([base])
    writer([{**base, "events_flushed": 10, "events_dropped": 0}])
    row = conn.execute(
        "SELECT events_flushed, events_dropped FROM fact_collector_health WHERE session_id='01SESSION'"
    ).fetchone()
    assert (row["events_flushed"], row["events_dropped"]) == (10, 0)


# ---------- resilience ----------


def test_bad_event_does_not_stop_batch(conn):
    writer = SqlWriter(conn, logger=lambda _m: None)
    writer([{"type": "analysis_completed"}, _session_start()])  # first is missing required keys
    # The session_start still lands.
    assert conn.execute("SELECT COUNT(*) FROM dim_session WHERE session_id='01SESSION'").fetchone()[0] == 1


def test_unknown_event_type_is_silently_skipped(conn):
    writer = SqlWriter(conn)
    writer([{"type": "unknown_future_event", "session_id": "X"}])
    assert conn.execute("SELECT COUNT(*) FROM dim_session").fetchone()[0] == 0
