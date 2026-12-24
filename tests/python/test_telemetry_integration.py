"""Telemetry end-to-end: real engine subprocess, real sidecar, real store.

These tests exercise the full pipeline the extension uses in production:
  * spawn `python -m ingredientguard analyze --stdin-json` with a
    telemetry block and verify the emitted `analysis_completed` event
    survives a round-trip through `SqlWriter`;
  * spawn `python -m ingredientguard.telemetry.sidecar` and feed it
    NDJSON over stdin, then verify the store;
  * exercise the `__IG_CONTROL__ {"command":"reset"}` protocol through
    the real sidecar and confirm `dim_dataset*` is preserved.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from ingredientguard.telemetry.sinks import TELEMETRY_STDERR_MARKER
from ingredientguard.telemetry.store import open_store
from ingredientguard.telemetry.writer import SqlWriter

from conftest import SAMPLES

PIPELINE = Path(__file__).resolve().parents[2] / "pipeline"


def _env() -> dict:
    return {
        **os.environ,
        "PYTHONPATH": str(PIPELINE),
        "PYTHONIOENCODING": "utf-8",
        "PYTHONUTF8": "1",
    }


def _run_engine(request_body: dict) -> tuple[dict, list[dict]]:
    """Spawn the real engine, return `(report, telemetry_events_from_stderr)`."""
    completed = subprocess.run(
        [sys.executable, "-m", "ingredientguard", "analyze", "--stdin-json"],
        input=json.dumps(request_body).encode("utf-8"),
        capture_output=True,
        timeout=30,
        env=_env(),
    )
    assert completed.returncode == 0, completed.stderr.decode(errors="replace")
    stdout_tail = completed.stdout.decode(errors="replace").strip().splitlines()[-1]
    report = json.loads(stdout_tail)
    events: list[dict] = []
    marker_prefix = f"{TELEMETRY_STDERR_MARKER} "
    for line in completed.stderr.decode(errors="replace").splitlines():
        if line.startswith(marker_prefix):
            events.append(json.loads(line[len(marker_prefix) :]))
    return report, events


# ---------- live engine → writer → store ----------


def test_live_engine_analysis_completed_persists_through_writer(tmp_path):
    request = {
        "dataset": str(SAMPLES),
        "text": "sugar, palm oil",
        "threshold": 0.86,
        "profile": {"strictness": "balanced"},
        "llm": {"provider": "none", "timeout_ms": 1000},
        "alternatives": True,
        "telemetry": {
            "session_id": "01INTEGRATION",
            "extension_version": "0.1.0-test",
            "capture_raw_text": False,
            "trigger": "palette",
            "input_source": "paste",
            "cache_outcome": "miss",
            "spawn_latency_ms": 5,
        },
    }
    report, events = _run_engine(request)
    assert len(events) == 1, f"expected one event, got {len(events)}"
    event = events[0]
    assert event["type"] == "analysis_completed"
    assert event["report_fingerprint"] == report["engine"]["fingerprint"]
    assert event["trigger"] == "palette"
    assert event["cache_outcome"] == "miss"
    # raw_text was not captured: hashes only, no plain text.
    assert all("raw_text" not in row for row in event["lineage"])
    assert all(row["raw_text_hash"] for row in event["lineage"])

    con = open_store(tmp_path / "integration.sqlite")
    try:
        SqlWriter(con)([event])
        # Fact + dim bookkeeping:
        row = con.execute(
            "SELECT report_fingerprint, trigger, cache_outcome, score, grade"
            " FROM fact_analysis"
        ).fetchone()
        assert row["report_fingerprint"] == report["engine"]["fingerprint"]
        assert row["trigger"] == "palette"
        assert row["cache_outcome"] == "miss"

        # dim_dataset_entry populated for the matched ingredients the event
        # actually referenced (lineage grain = per leaf).
        lineage_count = con.execute("SELECT COUNT(*) FROM fact_ingredient_lineage").fetchone()[0]
        assert lineage_count == len(event["lineage"])
        matched_ids = {r["entry_id"] for r in event["lineage"] if r.get("entry_id")}
        stored_ids = {
            r["entry_id"]
            for r in con.execute("SELECT entry_id FROM dim_dataset_entry").fetchall()
        }
        assert matched_ids.issubset(stored_ids)

        # BI views aggregate the fact row correctly.
        ops = con.execute("SELECT analyses, avg_duration_ms FROM v_bi_operational").fetchone()
        assert ops["analyses"] == 1
        assert ops["avg_duration_ms"] is not None
    finally:
        con.close()


def test_live_engine_with_captureRawText_includes_plain_text(tmp_path):
    request = {
        "dataset": str(SAMPLES),
        "text": "Sugar, salt",
        "threshold": 0.86,
        "profile": {"strictness": "balanced"},
        "llm": {"provider": "none", "timeout_ms": 1000},
        "alternatives": True,
        "telemetry": {
            "session_id": "01RAW",
            "extension_version": "0.1.0-test",
            "capture_raw_text": True,
            "trigger": "palette",
            "input_source": "paste",
            "cache_outcome": "miss",
            "spawn_latency_ms": 1,
        },
    }
    _report, events = _run_engine(request)
    event = events[0]
    raw_values = [row.get("raw_text") for row in event["lineage"]]
    assert all(v is not None for v in raw_values), raw_values
    assert "Sugar" in raw_values


# ---------- cache_hit UI event ----------


def test_cache_hit_ui_event_round_trips(tmp_path):
    """The extension emits `cache_hit` when the TS cache short-circuits.
    Verify the writer persists it with the right event_type and payload."""
    con = open_store(tmp_path / "cache.sqlite")
    try:
        SqlWriter(con)([
            {
                "type": "session_start",
                "session_id": "01CH",
                "occurred_at": "2026-12-01T00:00:00Z",
                "extension_version": "0.1.0",
                "engine_version": "0.1.0",
                "platform": "linux",
            },
            {
                "type": "ui_event",
                "session_id": "01CH",
                "occurred_at": "2026-12-01T00:00:01Z",
                "event_type": "cache_hit",
                "report_fingerprint": "rp-cached",
                "payload": json.dumps({"score": 80, "grade": "B", "trigger": "palette", "input_source": "paste"}),
            },
        ])
        row = con.execute(
            "SELECT event_type, report_fingerprint, payload FROM fact_ui_event WHERE event_type='cache_hit'"
        ).fetchone()
        assert row is not None
        assert row["report_fingerprint"] == "rp-cached"
        parsed = json.loads(row["payload"])
        assert parsed["grade"] == "B"
        assert parsed["trigger"] == "palette"
    finally:
        con.close()


# ---------- real sidecar subprocess ----------


def _spawn_sidecar(store_path: Path, retention_days: int = 365) -> subprocess.Popen:
    return subprocess.Popen(
        [
            sys.executable,
            "-m",
            "ingredientguard.telemetry.sidecar",
            str(store_path),
            str(retention_days),
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=_env(),
    )


def test_sidecar_subprocess_ingests_stdin_events(tmp_path):
    store_path = tmp_path / "sidecar.sqlite"
    proc = _spawn_sidecar(store_path)
    try:
        lines = [
            json.dumps({
                "type": "session_start", "session_id": "01SC",
                "occurred_at": "2026-12-01T00:00:00Z",
                "extension_version": "0.1.0", "engine_version": "0.1.0", "platform": "linux",
            }),
            json.dumps({
                "type": "ui_event", "session_id": "01SC",
                "occurred_at": "2026-12-01T00:00:01Z",
                "event_type": "webview_open",
            }),
        ]
        assert proc.stdin is not None
        proc.stdin.write(("\n".join(lines) + "\n").encode("utf-8"))
        proc.stdin.flush()
        proc.stdin.close()
        _stdout, stderr = proc.communicate(timeout=15)
    finally:
        if proc.poll() is None:
            proc.terminate()
    assert proc.returncode == 0, stderr.decode(errors="replace")

    con = open_store(store_path)
    try:
        assert con.execute("SELECT extension_version FROM dim_session WHERE session_id='01SC'").fetchone()["extension_version"] == "0.1.0"
        assert con.execute("SELECT event_type FROM fact_ui_event WHERE session_id='01SC'").fetchone()["event_type"] == "webview_open"
    finally:
        con.close()


def test_sidecar_reset_control_preserves_dim_dataset(tmp_path):
    """Full-stack reset: send `__IG_CONTROL__ {"command":"reset"}` through the
    real sidecar's stdin; dim_dataset + dim_dataset_entry survive, everything
    else is wiped."""
    store_path = tmp_path / "reset.sqlite"
    # Seed: a complete analysis row with dataset_snapshot + lineage.
    con = open_store(store_path)
    try:
        SqlWriter(con)([
            {
                "type": "analysis_completed",
                "session_id": "01R",
                "occurred_at": "2026-12-01T00:00:00Z",
                "report_fingerprint": "rp-reset",
                "dataset_fingerprint": "ds-reset",
                "profile_fingerprint": "pf-reset",
                "started_at": "2026-12-01T00:00:00Z",
                "completed_at": "2026-12-01T00:00:00Z",
                "duration_ms": 100,
                "trigger": "palette", "input_source": "paste", "cache_outcome": "miss",
                "score": 50, "grade": "C",
                "ingredients_total": 1, "ingredients_matched": 1,
                "ingredients_fuzzy": 0, "ingredients_unmatched": 0,
                "coverage": 1.0,
                "alert_count": 0,
                "llm_status": "disabled",
                "breakdown": [],
                "lineage": [
                    {
                        "ingredient_path": "1", "raw_text_hash": "h1",
                        "conjunction_split": False, "status": "MATCHED", "method": "exact",
                        "entry_id": "ig:sugar", "entry_source": "curated", "nova": 2,
                        "flags": ["added_sugar"],
                    },
                ],
                "alerts": [],
                "profile_snapshot": {
                    "profile_fingerprint": "pf-reset", "strictness": "balanced",
                    "prefer_minimally_processed": True, "flag_added_sugars": True,
                    "dairy_free_focus": False, "match_threshold": 0.86, "locale": "en",
                    "seen_first_at": "2026-12-01T00:00:00Z",
                },
                "dataset_snapshot": {
                    "dataset_fingerprint": "ds-reset", "dataset_version": "sample",
                    "built_at": "2026-11-01T00:00:00Z",
                    "ingredient_count": 10, "additive_count": 2, "heuristic_nova_count": 0,
                    "source_mix": "{}",
                    "entries": [{
                        "entry_id": "ig:sugar", "canonical_name": "sugar",
                        "flags": ["added_sugar"], "source": "curated", "is_heuristic_nova": False,
                    }],
                },
            },
        ])
    finally:
        con.close()

    # Now send reset through the real sidecar process.
    proc = _spawn_sidecar(store_path)
    try:
        assert proc.stdin is not None
        proc.stdin.write(b'__IG_CONTROL__ {"command":"reset"}\n')
        proc.stdin.flush()
        proc.stdin.close()
        _stdout, stderr = proc.communicate(timeout=15)
    finally:
        if proc.poll() is None:
            proc.terminate()
    assert proc.returncode == 0, stderr.decode(errors="replace")

    con = open_store(store_path)
    try:
        # Facts and session/profile dims wiped.
        assert con.execute("SELECT COUNT(*) FROM fact_analysis").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM fact_ingredient_lineage").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM dim_session").fetchone()[0] == 0
        assert con.execute("SELECT COUNT(*) FROM dim_health_profile").fetchone()[0] == 0
        # Dataset dims preserved so future lineage inserts have FK targets.
        assert con.execute(
            "SELECT COUNT(*) FROM dim_dataset WHERE dataset_fingerprint='ds-reset'"
        ).fetchone()[0] == 1
        assert con.execute(
            "SELECT COUNT(*) FROM dim_dataset_entry WHERE entry_id='ig:sugar'"
        ).fetchone()[0] == 1
    finally:
        con.close()


# ---------- engine silence when telemetry is absent ----------


def test_live_engine_emits_no_telemetry_when_block_absent():
    request = {
        "dataset": str(SAMPLES),
        "text": "sugar, salt",
        "threshold": 0.86,
        "profile": {"strictness": "balanced"},
        "llm": {"provider": "none", "timeout_ms": 1000},
        "alternatives": True,
    }
    _report, events = _run_engine(request)
    assert events == []
