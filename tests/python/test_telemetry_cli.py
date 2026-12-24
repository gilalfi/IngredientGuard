"""CLI telemetry wiring: a request with a `telemetry` block drives
Step 5's branch, and the StderrCollector emits exactly one marker line."""
from __future__ import annotations

import io
import json

from ingredientguard.cli import run_request
from ingredientguard.telemetry.sinks import TELEMETRY_STDERR_MARKER, StderrCollector

from conftest import SAMPLES


def test_request_without_telemetry_key_is_byte_identical():
    baseline = run_request({"dataset": str(SAMPLES), "text": "sugar, salt"})
    with_empty = run_request({"dataset": str(SAMPLES), "text": "sugar, salt", "telemetry": None})
    assert baseline == with_empty


def test_request_with_telemetry_fires_the_engine_branch(monkeypatch):
    collected: list[str] = []

    # Pipe StderrCollector output into our list instead of the real stderr.
    stream = io.StringIO()
    real_collector = StderrCollector(stream=stream)
    monkeypatch.setattr(
        "ingredientguard.telemetry.sinks.StderrCollector",
        lambda: real_collector,
    )

    report = run_request({
        "dataset": str(SAMPLES),
        "text": "sugar, palm oil",
        "telemetry": {
            "session_id": "01TESTSESSIONULID",
            "extension_version": "0.1.0",
            "capture_raw_text": False,
            "trigger": "palette",
            "input_source": "paste",
            "cache_outcome": "miss",
            "spawn_latency_ms": 7,
        },
    })
    lines = [l for l in stream.getvalue().splitlines() if l.strip()]
    collected.extend(lines)
    assert len(lines) == 1, f"expected a single marker line, got {lines!r}"
    assert lines[0].startswith(f"{TELEMETRY_STDERR_MARKER} ")
    event = json.loads(lines[0][len(TELEMETRY_STDERR_MARKER) + 1 :])
    assert event["type"] == "analysis_completed"
    assert event["session_id"] == "01TESTSESSIONULID"
    assert event["trigger"] == "palette"
    assert event["input_source"] == "paste"
    assert event["cache_outcome"] == "miss"
    assert event["spawn_latency_ms"] == 7
    assert event["report_fingerprint"] == report["engine"]["fingerprint"]


def test_telemetry_block_missing_session_id_is_noop():
    # Without a session_id there is nothing to attribute events to; CLI
    # treats the block as absent (silent in v1).
    report = run_request({
        "dataset": str(SAMPLES),
        "text": "sugar",
        "telemetry": {"trigger": "palette"},
    })
    assert report["score"] >= 0


def test_stderr_collector_writes_nothing_without_event():
    stream = io.StringIO()
    c = StderrCollector(stream=stream)
    # No emit calls -> nothing written.
    assert stream.getvalue() == ""
    # Emitting produces one framed NDJSON line ending in '\n'.
    c.emit({"type": "ui_event", "session_id": "01", "occurred_at": "x", "event_type": "test"})
    out = stream.getvalue()
    assert out.endswith("\n")
    assert out.startswith(f"{TELEMETRY_STDERR_MARKER} ")
    event = json.loads(out[len(TELEMETRY_STDERR_MARKER) + 1 :])
    assert event["type"] == "ui_event"
