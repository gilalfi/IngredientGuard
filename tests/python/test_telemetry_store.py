"""Telemetry store tests: schema shape, PRAGMAs, migration idempotence,
FK cascades, and the NULL-entry_id lineage path for UNMATCHED rows."""
from __future__ import annotations

import sqlite3

import pytest

from ingredientguard.telemetry import ids
from ingredientguard.telemetry.schema import SCHEMA_VERSION
from ingredientguard.telemetry.store import open_store


# ---------- shape and PRAGMAs ----------


def test_open_store_creates_expected_tables_and_views(tmp_path):
    con = open_store(tmp_path / "t.sqlite")
    try:
        tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        views = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='view'")}
    finally:
        con.close()
    assert {
        "meta",
        "dim_session",
        "dim_dataset",
        "dim_dataset_entry",
        "dim_health_profile",
        "fact_analysis",
        "fact_score_breakdown",
        "fact_ingredient_lineage",
        "fact_alert",
        "fact_ui_event",
        "fact_collector_health",
    }.issubset(tables)
    assert {
        "v_bi_operational",
        "v_bi_coverage",
        "v_bi_unmatched_hotlist",
        "v_bi_lineage_flow",
        "v_bi_score_components",
        "v_bi_dataset_quality",
    }.issubset(views)


def test_open_store_records_schema_version(tmp_path):
    con = open_store(tmp_path / "t.sqlite")
    try:
        row = con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
    finally:
        con.close()
    assert row is not None
    assert int(row["value"]) == SCHEMA_VERSION


def test_pragmas_applied_on_every_connection(tmp_path):
    path = tmp_path / "t.sqlite"
    for _ in range(2):
        con = open_store(path)
        try:
            assert con.execute("PRAGMA foreign_keys").fetchone()[0] == 1
            assert con.execute("PRAGMA synchronous").fetchone()[0] == 1  # NORMAL
            assert con.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        finally:
            con.close()


# ---------- idempotence ----------


def test_reopen_preserves_data_and_does_not_rerun_migrations(tmp_path):
    path = tmp_path / "t.sqlite"
    con = open_store(path)
    try:
        con.execute(
            "INSERT INTO dim_session (session_id, started_at, extension_version, engine_version, platform)"
            " VALUES (?, ?, ?, ?, ?)",
            (ids.new_ulid(), "2026-01-01T00:00:00Z", "0.1.0", "0.1.0", "win32"),
        )
        con.commit()
    finally:
        con.close()

    con = open_store(path)
    try:
        assert con.execute("SELECT COUNT(*) FROM dim_session").fetchone()[0] == 1
        row = con.execute("SELECT value FROM meta WHERE key='schema_version'").fetchone()
        assert int(row["value"]) == SCHEMA_VERSION
    finally:
        con.close()


# ---------- FK cascade ----------


def _seed(con: sqlite3.Connection, *, with_entry: bool = True):
    session_id = ids.new_ulid()
    dataset_fp = "sha256-" + "a" * 60
    profile_fp = "sha256-" + "b" * 60
    report_fp = "sha256-" + "c" * 60

    con.execute(
        "INSERT INTO dim_session (session_id, started_at, extension_version, engine_version, platform)"
        " VALUES (?, ?, ?, ?, ?)",
        (session_id, "2026-01-01T00:00:00Z", "0.1.0", "0.1.0", "linux"),
    )
    con.execute(
        "INSERT INTO dim_dataset (dataset_fingerprint, dataset_version, built_at,"
        " ingredient_count, additive_count, heuristic_nova_count, source_mix)"
        " VALUES (?, ?, ?, ?, ?, ?, ?)",
        (dataset_fp, "test-ds", "2026-01-01T00:00:00Z", 100, 20, 5, '{"curated":100}'),
    )
    con.execute(
        "INSERT INTO dim_health_profile (profile_fingerprint, strictness,"
        " prefer_minimally_processed, flag_added_sugars, dairy_free_focus,"
        " match_threshold, locale, seen_first_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (profile_fp, "balanced", 1, 1, 0, 0.86, "en", "2026-01-01T00:00:00Z"),
    )
    if with_entry:
        con.execute(
            "INSERT INTO dim_dataset_entry (dataset_fingerprint, entry_id, canonical_name,"
            " category, nova, flags, source, is_heuristic_nova)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (dataset_fp, "ig:sugar", "sugar", "sweetener", 2, '["added_sugar"]', "curated", 0),
        )
    con.execute(
        "INSERT INTO fact_analysis (report_fingerprint, session_id, started_at, completed_at,"
        " duration_ms, dataset_fingerprint, profile_fingerprint, trigger, input_source,"
        " cache_outcome, llm_status, score, grade, ingredients_total, ingredients_matched,"
        " ingredients_fuzzy, ingredients_unmatched, coverage, alert_count)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            report_fp, session_id, "2026-01-01T00:00:00Z", "2026-01-01T00:00:01Z",
            1000, dataset_fp, profile_fp, "palette", "paste",
            "miss", "disabled", 80, "B", 3, 3, 0, 0, 1.0, 0,
        ),
    )
    con.commit()
    return dataset_fp, report_fp


def test_delete_analysis_cascades_to_children(tmp_path):
    con = open_store(tmp_path / "t.sqlite")
    try:
        dataset_fp, report_fp = _seed(con)
        con.execute(
            "INSERT INTO fact_ingredient_lineage (report_fingerprint, ingredient_path,"
            " raw_text_hash, conjunction_split, status, dataset_fingerprint, entry_id)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (report_fp, "1", "hash-sugar", 0, "MATCHED", dataset_fp, "ig:sugar"),
        )
        con.execute(
            "INSERT INTO fact_score_breakdown (report_fingerprint, component_key, points,"
            " max_magnitude, cap_reached, reason_count)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (report_fp, "added_sugars", -25.0, 25.0, 1, 2),
        )
        con.execute(
            "INSERT INTO fact_alert (report_fingerprint, alert_id, level) VALUES (?, ?, ?)",
            (report_fp, "sugar_fat_dominant", "high"),
        )
        con.commit()
        assert con.execute("SELECT COUNT(*) FROM fact_ingredient_lineage").fetchone()[0] == 1

        con.execute("DELETE FROM fact_analysis WHERE report_fingerprint = ?", (report_fp,))
        con.commit()

        assert con.execute("SELECT COUNT(*) FROM fact_ingredient_lineage").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM fact_score_breakdown").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM fact_alert").fetchone()[0] == 0
    finally:
        con.close()


# ---------- NULL entry_id (the UNMATCHED path) ----------


def test_lineage_null_entry_id_is_allowed(tmp_path):
    """UNMATCHED ingredients have entry_id = NULL: composite FK must not fire."""
    con = open_store(tmp_path / "t.sqlite")
    try:
        dataset_fp, report_fp = _seed(con, with_entry=False)
        con.execute(
            "INSERT INTO fact_ingredient_lineage (report_fingerprint, ingredient_path,"
            " raw_text_hash, conjunction_split, status, dataset_fingerprint, entry_id,"
            " nearest_candidate_entry_id, nearest_candidate_distance)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (report_fp, "1", "hash-unknown", 0, "UNMATCHED", dataset_fp, None, "ig:sugar", 0.42),
        )
        con.commit()
        row = con.execute(
            "SELECT entry_id, status, nearest_candidate_entry_id FROM fact_ingredient_lineage"
            " WHERE report_fingerprint = ?",
            (report_fp,),
        ).fetchone()
    finally:
        con.close()
    assert row["entry_id"] is None
    assert row["status"] == "UNMATCHED"
    assert row["nearest_candidate_entry_id"] == "ig:sugar"


def test_lineage_rejects_non_null_entry_id_without_matching_parent(tmp_path):
    """A non-null entry_id that isn't in dim_dataset_entry must fail the FK."""
    con = open_store(tmp_path / "t.sqlite")
    try:
        dataset_fp, report_fp = _seed(con, with_entry=False)
        with pytest.raises(sqlite3.IntegrityError):
            con.execute(
                "INSERT INTO fact_ingredient_lineage (report_fingerprint, ingredient_path,"
                " raw_text_hash, conjunction_split, status, dataset_fingerprint, entry_id)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (report_fp, "1", "hash-x", 0, "MATCHED", dataset_fp, "ig:nonexistent"),
            )
    finally:
        con.close()


# ---------- ULID smoke ----------


def test_ulid_shape_and_time_order():
    a = ids.new_ulid()
    b = ids.new_ulid()
    assert len(a) == 26 and len(b) == 26
    assert a != b
    for ch in a + b:
        assert ch in "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def test_ulid_is_time_ordered_across_different_timestamps():
    earlier = ids.new_ulid(now_ms=1_700_000_000_000)
    later = ids.new_ulid(now_ms=1_700_000_000_001)
    assert earlier < later


def test_ulid_rejects_out_of_range_timestamp():
    with pytest.raises(ValueError):
        ids.new_ulid(now_ms=-1)
    with pytest.raises(ValueError):
        ids.new_ulid(now_ms=1 << 48)
