"""Engine instrumentation: `analyze_text()` emits a single
AnalysisCompletedEvent when a TelemetryContext is supplied, and is
byte-identical when it isn't."""
from __future__ import annotations

import hashlib
import json

import pytest

from ingredientguard.analyze import AnalysisOptions, analyze_text
from ingredientguard.scoring import HealthProfile
from ingredientguard.telemetry import TelemetryContext
from ingredientguard.telemetry.events import CATALOG

from conftest import PRODUCTS


class RecordingCollector:
    def __init__(self) -> None:
        self.events: list[dict] = []

    def emit(self, event: dict) -> None:
        self.events.append(event)


def _ctx(**kw) -> TelemetryContext:
    kw.setdefault("session_id", "01TEST")
    kw.setdefault("extension_version", "0.1.0")
    kw.setdefault("trigger", "palette")
    kw.setdefault("input_source", "paste")
    kw.setdefault("cache_outcome", "miss")
    return TelemetryContext(collector=RecordingCollector(), **kw)


# ---------- byte-identical when telemetry is None ----------


def test_default_call_remains_byte_identical(store):
    text = "sugar, palm oil, citric acid"
    options = AnalysisOptions.for_dataset(PRODUCTS.parent, profile=HealthProfile())
    without = analyze_text(text, store, options)
    with_tel = analyze_text(text, store, options, telemetry=_ctx())
    # Dropping the telemetry context must not change the report content.
    assert without == with_tel


# ---------- one event per call ----------


def test_single_event_emitted_shape_matches_catalog(store):
    tel = _ctx()
    report = analyze_text("sugar, palm oil, citric acid", store, telemetry=tel)
    events = tel.collector.events
    assert len(events) == 1
    event = events[0]
    assert event["type"] == "analysis_completed"
    expected_fields = set(CATALOG["analysis_completed"].keys()) | {"type"}
    # dataset_snapshot is optional across calls; it should appear on the
    # first call for a fingerprint (this one).
    assert set(event.keys()) <= expected_fields
    required = {k for k, v in CATALOG["analysis_completed"].items() if not v["optional"]} | {"type"}
    assert required <= set(event.keys())
    # Fingerprint on the event matches the report's fingerprint.
    assert event["report_fingerprint"] == report["engine"]["fingerprint"]
    assert event["session_id"] == "01TEST"


# ---------- raw text gating ----------


def test_raw_text_hash_always_present_and_text_gated(store):
    tel_hidden = _ctx(capture_raw_text=False)
    tel_shown = _ctx(capture_raw_text=True)
    analyze_text("Sugar, Palm Oil", store, telemetry=tel_hidden)
    analyze_text("Sugar, Palm Oil", store, telemetry=tel_shown)
    hidden_rows = tel_hidden.collector.events[0]["lineage"]
    shown_rows = tel_shown.collector.events[0]["lineage"]
    assert len(hidden_rows) == 2 == len(shown_rows)
    expected_sugar_hash = hashlib.sha256("Sugar".encode("utf-8")).hexdigest()
    assert hidden_rows[0]["raw_text_hash"] == expected_sugar_hash
    assert shown_rows[0]["raw_text_hash"] == expected_sugar_hash
    # Hidden mode: raw_text and normalized_text absent / None.
    assert "raw_text" not in hidden_rows[0]
    assert "normalized_text" not in hidden_rows[0]
    # Shown mode: both present and faithful.
    assert shown_rows[0]["raw_text"] == "Sugar"
    assert shown_rows[0]["normalized_text"] == "sugar"


# ---------- lineage grain matches leaves ----------


def test_lineage_has_one_row_per_leaf_and_carries_entry_source(store):
    tel = _ctx()
    report = analyze_text("sugar, palm oil, citric acid", store, telemetry=tel)
    event = tel.collector.events[0]
    scored_leaves = [r for r in report["ingredients"] if r["scored"]]
    assert len(event["lineage"]) == len(scored_leaves)
    for row in event["lineage"]:
        assert row["ingredient_path"]
        assert row["raw_text_hash"]
        # MATCHED rows carry entry_source, UNMATCHED do not.
        if row["status"] == "MATCHED":
            assert row["entry_id"]
            assert row["entry_source"]


def test_unmatched_row_has_null_entry_and_nearest_candidate(store):
    tel = _ctx()
    # "flurblepop" is nowhere near the dataset: UNMATCHED with candidates
    # likely empty or weak.
    analyze_text("sugar, flurblepop", store, telemetry=tel)
    event = tel.collector.events[0]
    unmatched = [r for r in event["lineage"] if r["status"] == "UNMATCHED"]
    assert unmatched, "expected at least one unmatched row"
    row = unmatched[0]
    assert row["entry_id"] is None
    assert row["entry_source"] is None
    # nearest_candidate_* may be None if no candidate cleared the floor; if
    # present it must be a distance in [0, 1].
    if row["nearest_candidate_distance"] is not None:
        assert 0.0 <= row["nearest_candidate_distance"] <= 1.0


# ---------- breakdown rows ----------


def test_breakdown_rows_and_cap_detection(store):
    tel = _ctx()
    # Heavy sugar + palm fat label: cap on added_sugars should fire.
    analyze_text("sugar, palm oil, salt", store, telemetry=tel)
    event = tel.collector.events[0]
    by_key = {b["component_key"]: b for b in event["breakdown"]}
    assert "added_sugars" in by_key
    sugars = by_key["added_sugars"]
    assert sugars["max_magnitude"] == 25.0
    assert sugars["cap_reached"] is True  # |points| should equal the cap
    # Disabled components (e.g. dairy) have cap_reached False regardless of
    # their max_magnitude.
    dairy = by_key["dairy"]
    assert dairy["cap_reached"] is False


# ---------- alerts ----------


def test_alerts_and_highest_level(store):
    tel = _ctx()
    # This label triggers the sugar_fat_dominant 'high' alert (short list,
    # sugar + palm fat + refined oil).
    analyze_text("sugar, palm oil, sunflower oil, salt", store, telemetry=tel)
    event = tel.collector.events[0]
    assert event["alert_count"] >= 1
    assert event["highest_alert_level"] == "high"
    ids = {a["alert_id"] for a in event["alerts"]}
    assert "sugar_fat_dominant" in ids


def test_no_alerts_leaves_highest_level_null(store):
    tel = _ctx()
    analyze_text("whole wheat flour, water, salt", store, telemetry=tel)
    event = tel.collector.events[0]
    if event["alert_count"] == 0:
        assert event["highest_alert_level"] is None


# ---------- dataset_snapshot de-duplication ----------


def test_dataset_snapshot_only_on_first_seen(store):
    tel = _ctx()
    analyze_text("sugar", store, telemetry=tel)
    analyze_text("salt", store, telemetry=tel)
    first, second = tel.collector.events
    assert "dataset_snapshot" in first
    assert "dataset_snapshot" not in second
    snap = first["dataset_snapshot"]
    # entries only lists entries referenced by this analysis (just sugar).
    entry_ids = {e["entry_id"] for e in snap["entries"]}
    assert "ig:sugar" in entry_ids
    assert snap["dataset_fingerprint"] == store.fingerprint
    # source_mix is a JSON string of a dict.
    parsed_mix = json.loads(snap["source_mix"])
    assert isinstance(parsed_mix, dict)
    assert sum(parsed_mix.values()) >= snap["ingredient_count"]


# ---------- profile fingerprint stable ----------


def test_profile_fingerprint_changes_with_strictness(store):
    tel_a = _ctx()
    tel_b = _ctx()
    analyze_text("sugar", store, AnalysisOptions(profile=HealthProfile(strictness="balanced")), telemetry=tel_a)
    analyze_text("sugar", store, AnalysisOptions(profile=HealthProfile(strictness="strict")), telemetry=tel_b)
    assert tel_a.collector.events[0]["profile_fingerprint"] != tel_b.collector.events[0]["profile_fingerprint"]


# ---------- latency fields ----------


def test_latency_fields_are_non_negative_integers(store):
    tel = _ctx(spawn_latency_ms=42)
    analyze_text("sugar", store, telemetry=tel)
    event = tel.collector.events[0]
    assert isinstance(event["engine_latency_ms"], int)
    assert event["engine_latency_ms"] >= 0
    assert event["spawn_latency_ms"] == 42
    # LLM is disabled on the sample dataset by default.
    assert event["llm_status"] == "disabled"
    assert event["llm_latency_ms"] is None
    assert event["duration_ms"] >= event["engine_latency_ms"]


# ---------- collector failure is swallowed ----------


class FailingCollector:
    def emit(self, _event):
        raise RuntimeError("sink down")


def test_collector_failure_does_not_break_analysis(store):
    tel = TelemetryContext(collector=FailingCollector(), session_id="01TEST")
    report = analyze_text("sugar, salt", store, telemetry=tel)
    assert report["score"]  # the analysis still returned a report


# ---------- byte-identical determinism across calls ----------


def test_telemetry_does_not_change_report_determinism(store):
    text = "sugar, palm oil"
    r1 = analyze_text(text, store, telemetry=_ctx())
    r2 = analyze_text(text, store, telemetry=_ctx())
    assert r1 == r2
