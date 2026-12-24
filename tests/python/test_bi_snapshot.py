"""BI snapshot tool: sanitization + k-anonymity floor + manifest shape."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from ingredientguard.telemetry.store import open_store
from ingredientguard.telemetry.writer import SqlWriter

TOOL_PATH = Path(__file__).resolve().parents[2] / "tools" / "bi_snapshot.py"


@pytest.fixture(scope="module")
def snap():
    spec = importlib.util.spec_from_file_location("bi_snapshot", TOOL_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["bi_snapshot"] = module
    spec.loader.exec_module(module)
    return module


# ---------- helpers ----------


def _analysis(report_fingerprint: str, dataset_fp: str, *, score: int = 42, grade: str = "D"):
    return {
        "type": "analysis_completed",
        "session_id": "01S",
        "occurred_at": "2026-12-01T00:00:01Z",
        "report_fingerprint": report_fingerprint,
        "dataset_fingerprint": dataset_fp,
        "profile_fingerprint": "pf",
        "started_at": "2026-12-01T00:00:00Z",
        "completed_at": "2026-12-01T00:00:01Z",
        "duration_ms": 100,
        "trigger": "palette", "input_source": "paste", "cache_outcome": "miss",
        "score": score, "grade": grade,
        "ingredients_total": 1, "ingredients_matched": 0,
        "ingredients_fuzzy": 0, "ingredients_unmatched": 1,
        "coverage": 0.0,
        "alert_count": 0, "llm_status": "disabled",
        "breakdown": [],
        "lineage": [],
        "alerts": [],
        "profile_snapshot": {
            "profile_fingerprint": "pf", "strictness": "balanced",
            "prefer_minimally_processed": True, "flag_added_sugars": True,
            "dairy_free_focus": False, "match_threshold": 0.86, "locale": "en",
            "seen_first_at": "2026-12-01T00:00:00Z",
        },
        "dataset_snapshot": {
            "dataset_fingerprint": dataset_fp, "dataset_version": "sample",
            "built_at": "2026-11-01T00:00:00Z",
            "ingredient_count": 10, "additive_count": 2, "heuristic_nova_count": 0,
            "source_mix": "{}",
            "entries": [],
        },
    }


def _unmatched_lineage_row(report_fp: str, dataset_fp: str, path: str, raw_hash: str, raw_text: str | None = None):
    row = {
        "ingredient_path": path, "raw_text_hash": raw_hash,
        "conjunction_split": False, "status": "UNMATCHED",
        "nearest_candidate_entry_id": "ig:sugar",
        "nearest_candidate_distance": 0.4,
    }
    if raw_text is not None:
        row["raw_text"] = raw_text
        row["normalized_text"] = raw_text.lower()
    return row


def _seed(store_path: Path, *, frequent_hash_count: int = 6, rare_hash_count: int = 2):
    """Seed enough analyses that `frequent-hash` crosses the k-anonymity floor
    and `rare-hash` does not."""
    con = open_store(store_path)
    try:
        writer = SqlWriter(con)
        # Each analysis has one UNMATCHED row.
        events = []
        for i in range(frequent_hash_count):
            rp = f"rp-freq-{i}"
            event = _analysis(rp, "ds")
            event["lineage"] = [
                _unmatched_lineage_row(rp, "ds", "1", "frequent-hash", raw_text="unobtainium sugar")
            ]
            events.append(event)
        for i in range(rare_hash_count):
            rp = f"rp-rare-{i}"
            event = _analysis(rp, "ds")
            event["lineage"] = [
                _unmatched_lineage_row(rp, "ds", "1", "rare-hash", raw_text="unicorn dust")
            ]
            events.append(event)
        writer(events)
    finally:
        con.close()


# ---------- pure sanitization unit tests ----------


def test_redact_drops_raw_text_columns(snap):
    row = {
        "ingredient_path": "1",
        "raw_text_hash": "h",
        "raw_text": "sugar",
        "normalized_text": "sugar",
        "sample_raw_text": "sugar",
        "status": "MATCHED",
    }
    redacted = snap.redact(row)
    for forbidden in ("raw_text", "normalized_text", "sample_raw_text"):
        assert forbidden not in redacted
    assert redacted["raw_text_hash"] == "h"
    assert redacted["status"] == "MATCHED"


def test_apply_k_anonymity_drops_rows_below_floor(snap):
    rows = [
        {"raw_text_hash": "a", "occurrences": 10},
        {"raw_text_hash": "b", "occurrences": 5},   # == floor, kept
        {"raw_text_hash": "c", "occurrences": 4},   # below, dropped
        {"raw_text_hash": "d", "occurrences": 1},
        {"raw_text_hash": "e"},                      # missing, dropped
    ]
    kept = snap.apply_k_anonymity(rows)
    assert [r["raw_text_hash"] for r in kept] == ["a", "b"]


def test_apply_k_anonymity_respects_custom_floor(snap):
    rows = [{"occurrences": 3}, {"occurrences": 2}]
    assert snap.apply_k_anonymity(rows, floor=3) == [{"occurrences": 3}]


def test_sanitize_view_floors_only_the_unmatched_hotlist(snap):
    rows = [{"occurrences": 1, "raw_text": "zzz"}, {"occurrences": 1}]
    # Any other view: rows survive, but raw_text is still redacted.
    out = snap.sanitize_view("v_bi_operational", rows)
    assert out == [{"occurrences": 1}, {"occurrences": 1}]
    # unmatched_hotlist: both dropped below floor=5.
    assert snap.sanitize_view("v_bi_unmatched_hotlist", rows) == []


# ---------- end-to-end ----------


def test_build_snapshots_enforces_floor_on_unmatched(tmp_path, snap):
    store = tmp_path / "t.sqlite"
    _seed(store, frequent_hash_count=6, rare_hash_count=2)
    snapshots = snap.build_snapshots(store)
    hashes = {row["raw_text_hash"] for row in snapshots["v_bi_unmatched_hotlist"]}
    assert "frequent-hash" in hashes
    assert "rare-hash" not in hashes


def test_build_snapshots_never_emits_raw_text(tmp_path, snap):
    store = tmp_path / "t.sqlite"
    _seed(store, frequent_hash_count=6)
    snapshots = snap.build_snapshots(store)
    for view, rows in snapshots.items():
        for row in rows:
            for forbidden in ("raw_text", "normalized_text", "sample_raw_text"):
                assert forbidden not in row, f"{view} leaked {forbidden!r}"


def test_build_manifest_shape(tmp_path, snap):
    store = tmp_path / "t.sqlite"
    _seed(store)
    snapshots = snap.build_snapshots(store)
    manifest = snap.build_manifest(snapshots, store_path=store, generated_at="2026-12-24T00:00:00Z")
    assert manifest["schema_version"] == 1
    assert manifest["k_anonymity_floor"] == 5
    assert manifest["source"] == "t.sqlite"  # path redacted to filename
    assert manifest["dataset_version"] == "sample"
    assert set(manifest["row_counts"]) == set(snap.BI_VIEWS)
    assert "raw_text" in manifest["redacted_columns"]
    assert "normalized_text" in manifest["redacted_columns"]


def test_cli_writes_six_views_plus_manifest(tmp_path, snap):
    store = tmp_path / "t.sqlite"
    out = tmp_path / "snapshots"
    _seed(store)
    exit_code = snap.main(["--store", str(store), "--out", str(out)])
    assert exit_code == 0
    expected = {f"{v}.json" for v in snap.BI_VIEWS} | {"manifest.json"}
    actual = {p.name for p in out.iterdir()}
    assert expected == actual

    # The on-disk files parse back to lists / a dict and respect sanitization.
    for view in snap.BI_VIEWS:
        content = json.loads((out / f"{view}.json").read_text(encoding="utf-8"))
        assert isinstance(content, list)
        for row in content:
            assert "raw_text" not in row
            assert "normalized_text" not in row

    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["row_counts"]["v_bi_unmatched_hotlist"] == len(
        json.loads((out / "v_bi_unmatched_hotlist.json").read_text(encoding="utf-8"))
    )


def test_cli_rejects_missing_store(tmp_path, snap):
    missing = tmp_path / "nope.sqlite"
    with pytest.raises(SystemExit):
        snap.main(["--store", str(missing), "--out", str(tmp_path / "o")])
