"""Sidecar maintenance + reset control."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from ingredientguard.telemetry.sidecar import (
    _maybe_vacuum,
    _prune_retention,
    _reset_preserving_datasets,
    _utc_now_iso,
    main,
)
from ingredientguard.telemetry.store import open_store
from ingredientguard.telemetry.writer import SqlWriter


def _old_date_iso(days: int) -> str:
    dt = datetime.now(timezone.utc) - timedelta(days=days)
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def _seed_analysis(conn, *, report_fingerprint: str, completed_at: str, session_id: str = "01S"):
    conn.execute(
        "INSERT OR IGNORE INTO dim_session (session_id, started_at, extension_version, engine_version, platform)"
        " VALUES (?, ?, 'unknown', 'unknown', 'unknown')",
        (session_id, completed_at),
    )
    conn.execute(
        "INSERT OR IGNORE INTO dim_dataset (dataset_fingerprint, dataset_version, built_at,"
        " ingredient_count, additive_count, heuristic_nova_count, source_mix)"
        " VALUES ('ds', 'v1', ?, 0, 0, 0, '{}')",
        (completed_at,),
    )
    conn.execute(
        "INSERT OR IGNORE INTO dim_dataset_entry (dataset_fingerprint, entry_id, canonical_name,"
        " flags, source, is_heuristic_nova) VALUES ('ds', 'ig:x', 'x', '[]', 'curated', 0)"
    )
    conn.execute(
        "INSERT OR IGNORE INTO dim_health_profile (profile_fingerprint, strictness,"
        " prefer_minimally_processed, flag_added_sugars, dairy_free_focus, match_threshold, locale, seen_first_at)"
        " VALUES ('p', 'balanced', 1, 1, 0, 0.86, 'en', ?)",
        (completed_at,),
    )
    conn.execute(
        "INSERT OR IGNORE INTO fact_analysis (report_fingerprint, session_id, started_at, completed_at,"
        " duration_ms, dataset_fingerprint, profile_fingerprint, trigger, input_source, cache_outcome,"
        " llm_status, score, grade, ingredients_total, ingredients_matched, ingredients_fuzzy,"
        " ingredients_unmatched, coverage, alert_count)"
        " VALUES (?, ?, ?, ?, 100, 'ds', 'p', 'palette', 'paste', 'miss', 'disabled', 80, 'B', 1, 1, 0, 0, 1.0, 0)",
        (report_fingerprint, session_id, completed_at, completed_at),
    )
    conn.commit()


# ---------- retention ----------


def test_prune_retention_drops_old_facts_and_orphan_dims(tmp_path):
    con = open_store(tmp_path / "t.sqlite")
    try:
        _seed_analysis(con, report_fingerprint="old", completed_at=_old_date_iso(120))
        _seed_analysis(con, report_fingerprint="fresh", completed_at=_old_date_iso(1), session_id="01F")
        # Add an orphan health profile (used to point at the old analysis).
        con.commit()
        _prune_retention(con, retention_days=90, now_iso=_utc_now_iso())
        remaining = {r["report_fingerprint"] for r in con.execute("SELECT report_fingerprint FROM fact_analysis")}
        assert remaining == {"fresh"}
        # dim_session for the old row gets cleaned up (no fact references).
        sessions = {r["session_id"] for r in con.execute("SELECT session_id FROM dim_session")}
        assert sessions == {"01F"}
        # dim_dataset survives even without a referencing fact — it carries
        # the FK target for future lineage inserts (preserved on clear too).
        assert con.execute("SELECT COUNT(*) FROM dim_dataset").fetchone()[0] == 1
        assert con.execute("SELECT COUNT(*) FROM dim_dataset_entry").fetchone()[0] == 1
    finally:
        con.close()


# ---------- VACUUM scheduling ----------


def test_maybe_vacuum_runs_when_meta_missing_and_updates_timestamp(tmp_path):
    con = open_store(tmp_path / "t.sqlite")
    try:
        assert con.execute("SELECT value FROM meta WHERE key='last_vacuum_at'").fetchone() is None
        _maybe_vacuum(con, now_iso=_utc_now_iso())
        row = con.execute("SELECT value FROM meta WHERE key='last_vacuum_at'").fetchone()
        assert row is not None
        first_at = row["value"]
        _maybe_vacuum(con, now_iso=_utc_now_iso())  # fresh timestamp: skipped
        assert con.execute("SELECT value FROM meta WHERE key='last_vacuum_at'").fetchone()["value"] == first_at
    finally:
        con.close()


def test_maybe_vacuum_runs_when_last_vacuum_is_stale(tmp_path):
    con = open_store(tmp_path / "t.sqlite")
    try:
        # Seed a last_vacuum_at older than the 7-day threshold.
        stale = (datetime.now(timezone.utc) - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S")
        con.execute(
            "INSERT INTO meta (key, value) VALUES ('last_vacuum_at', ?)",
            (stale,),
        )
        con.commit()
        _maybe_vacuum(con, now_iso=_utc_now_iso())
        row = con.execute("SELECT value FROM meta WHERE key='last_vacuum_at'").fetchone()
        assert row["value"] != stale  # was refreshed
    finally:
        con.close()


# ---------- reset control ----------


def test_reset_preserves_dataset_dims(tmp_path):
    con = open_store(tmp_path / "t.sqlite")
    try:
        _seed_analysis(con, report_fingerprint="one", completed_at="2026-12-01 00:00:00")
        con.execute(
            "INSERT INTO fact_ui_event (session_id, occurred_at, event_type) VALUES ('01S', '2026-12-01T00:00:01Z', 'webview_open')"
        )
        con.commit()
        _reset_preserving_datasets(con)
        # Facts + session + profile gone:
        assert con.execute("SELECT COUNT(*) FROM fact_analysis").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM fact_ui_event").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM dim_session").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM dim_health_profile").fetchone()[0] == 0
        # Dataset dims preserved so new lineage inserts still resolve:
        assert con.execute("SELECT COUNT(*) FROM dim_dataset").fetchone()[0] == 1
        assert con.execute("SELECT COUNT(*) FROM dim_dataset_entry").fetchone()[0] == 1
    finally:
        con.close()


# ---------- end-to-end main() ----------


def test_main_ingests_stdin_lines(tmp_path, monkeypatch, capsys):
    import io

    stdin = io.StringIO(
        '{"type":"session_start","session_id":"01E2E","occurred_at":"2026-12-01T00:00:00Z","extension_version":"0.1.0","engine_version":"0.1.0","platform":"linux"}\n'
        '{"type":"ui_event","session_id":"01E2E","occurred_at":"2026-12-01T00:00:01Z","event_type":"webview_open"}\n'
    )
    monkeypatch.setattr("sys.stdin", stdin)
    exit_code = main([str(tmp_path / "t.sqlite"), "30"])
    assert exit_code == 0

    # Re-open the store to read back what landed.
    con = open_store(tmp_path / "t.sqlite")
    try:
        assert con.execute("SELECT extension_version FROM dim_session WHERE session_id='01E2E'").fetchone()["extension_version"] == "0.1.0"
        assert con.execute("SELECT event_type FROM fact_ui_event WHERE session_id='01E2E'").fetchone()["event_type"] == "webview_open"
    finally:
        con.close()
