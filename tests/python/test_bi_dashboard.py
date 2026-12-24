"""BI dashboard generator produces self-contained HTML from v_bi_* views."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

from ingredientguard.telemetry.store import open_store
from ingredientguard.telemetry.writer import SqlWriter

TOOL_PATH = Path(__file__).resolve().parents[2] / "tools" / "bi_dashboard.py"


@pytest.fixture(scope="module")
def bi_dashboard_module():
    spec = importlib.util.spec_from_file_location("bi_dashboard", TOOL_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["bi_dashboard"] = module
    spec.loader.exec_module(module)
    return module


def _seed(store_path: Path) -> None:
    con = open_store(store_path)
    try:
        writer = SqlWriter(con)
        writer([
            {
                "type": "session_start",
                "session_id": "01S",
                "occurred_at": "2026-12-01T00:00:00Z",
                "extension_version": "0.1.0",
                "engine_version": "0.1.0",
                "platform": "linux",
            },
            {
                "type": "analysis_completed",
                "session_id": "01S",
                "occurred_at": "2026-12-01T00:00:01Z",
                "report_fingerprint": "rp",
                "dataset_fingerprint": "ds",
                "profile_fingerprint": "pf",
                "started_at": "2026-12-01T00:00:00Z",
                "completed_at": "2026-12-01T00:00:01Z",
                "duration_ms": 500,
                "trigger": "palette",
                "input_source": "paste",
                "cache_outcome": "miss",
                "score": 42, "grade": "D",
                "ingredients_total": 2, "ingredients_matched": 1,
                "ingredients_fuzzy": 0, "ingredients_unmatched": 1,
                "coverage": 0.5,
                "alert_count": 1, "highest_alert_level": "high",
                "llm_status": "disabled",
                "breakdown": [
                    {"component_key": "added_sugars", "points": -25.0, "max_magnitude": 25.0, "cap_reached": True, "reason_count": 2},
                ],
                "lineage": [
                    {
                        "ingredient_path": "1", "raw_text_hash": "h1",
                        "conjunction_split": False, "status": "MATCHED", "method": "exact",
                        "entry_id": "ig:sugar", "entry_source": "curated", "nova": 2, "flags": ["added_sugar"],
                    },
                    {
                        "ingredient_path": "2", "raw_text_hash": "h2",
                        "conjunction_split": False, "status": "UNMATCHED",
                    },
                ],
                "alerts": [{"alert_id": "sugar_fat_dominant", "level": "high"}],
                "profile_snapshot": {
                    "profile_fingerprint": "pf", "strictness": "balanced",
                    "prefer_minimally_processed": True, "flag_added_sugars": True, "dairy_free_focus": False,
                    "match_threshold": 0.86, "locale": "en",
                    "seen_first_at": "2026-12-01T00:00:01Z",
                },
                "dataset_snapshot": {
                    "dataset_fingerprint": "ds", "dataset_version": "sample",
                    "built_at": "2026-11-01T00:00:00Z",
                    "ingredient_count": 10, "additive_count": 2, "heuristic_nova_count": 1,
                    "source_mix": '{"curated":10}',
                    "entries": [
                        {
                            "entry_id": "ig:sugar", "canonical_name": "sugar",
                            "flags": ["added_sugar"], "source": "curated", "is_heuristic_nova": False,
                        }
                    ],
                },
            },
            {
                "type": "ui_event", "session_id": "01S",
                "occurred_at": "2026-12-01T00:00:02Z",
                "event_type": "webview_open",
            },
        ])
    finally:
        con.close()


def test_load_views_returns_all_six(tmp_path, bi_dashboard_module):
    store = tmp_path / "t.sqlite"
    _seed(store)
    views = bi_dashboard_module.load_views(store, use_duckdb=False)
    assert set(views) == set(bi_dashboard_module.BI_VIEWS)
    assert views["v_bi_operational"][0]["analyses"] == 1
    assert views["v_bi_dataset_quality"][0]["dataset_version"] == "sample"


def test_render_html_is_self_contained(tmp_path, bi_dashboard_module):
    store = tmp_path / "t.sqlite"
    _seed(store)
    views = bi_dashboard_module.load_views(store, use_duckdb=False)
    html = bi_dashboard_module.render_html(views, store_path=store, generated_at="2026-12-24T00:00:00Z")
    # No external resources (no http/https refs, no CDN fetches).
    assert "http://" not in html
    assert "https://" not in html
    # Charts rendered inline.
    assert "<svg" in html
    assert "Daily analyses" in html
    assert "Average score component" in html
    # Manifest JSON embedded in the footer.
    assert "view_row_counts" in html


def test_cli_main_writes_html(tmp_path, bi_dashboard_module):
    store = tmp_path / "t.sqlite"
    out = tmp_path / "dash.html"
    _seed(store)
    exit_code = bi_dashboard_module.main(["--store", str(store), "--out", str(out)])
    assert exit_code == 0
    content = out.read_text(encoding="utf-8")
    assert content.startswith("<!doctype html>")
    assert "IngredientGuard BI dashboard" in content


def test_cli_rejects_missing_store(tmp_path, bi_dashboard_module):
    missing = tmp_path / "nope.sqlite"
    with pytest.raises(SystemExit):
        bi_dashboard_module.main(["--store", str(missing), "--out", str(tmp_path / "x.html")])
