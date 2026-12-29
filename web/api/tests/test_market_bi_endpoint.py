"""`GET /api/bi/market/*` — serves Market BI snapshots with the same
ETag / 304 / allow-list guarantees as the user-telemetry endpoints."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.bi import MARKET_SUBDIR, MARKET_VIEWS
from app.config import WebConfig
from app.main import create_app

from tests.conftest import SAMPLES


@pytest.fixture
def snapshots_dir(tmp_path: Path) -> Path:
    market = tmp_path / MARKET_SUBDIR
    market.mkdir(parents=True)
    # Minimal valid payloads for each view the allow-list exposes.
    (market / "market_category_summary.json").write_text(
        json.dumps({
            "schema_version": 1,
            "generated_at": "2026-12-28T00:00:00Z",
            "categories": [{
                "category": "sodas", "product_count": 10,
                "grade_counts": {"A": 0, "B": 0, "C": 1, "D": 4, "E": 5},
                "nova_counts": {"1": 0, "2": 1, "3": 1, "4": 8},
                "with_added_sugar": 9, "with_palm_oil": 0,
                "red_sticker_free_nova_4": 2,
            }],
        }) + "\n",
        encoding="utf-8",
    )
    (market / "market_top_offenders.json").write_text(
        json.dumps({
            "schema_version": 1,
            "generated_at": "2026-12-28T00:00:00Z",
            "offenders": [{
                "category": "sodas", "product_name": "Soda X", "barcode": None,
                "score": 12, "grade": "E", "nova": 4,
                "flags": ["added_sugar", "ultra_processed_marker"],
            }],
        }) + "\n",
        encoding="utf-8",
    )
    (market / "manifest.json").write_text(
        json.dumps({
            "schema_version": 1,
            "generated_at": "2026-12-28T00:00:00Z",
            "source": "off-israel.json",
            "kind": "market",
            "category_count": 1,
            "product_count": 10,
            "dataset_version": "sample",
            "moh_thresholds_per_100g": {"sugars_g": 22.5, "salt_g": 1.5, "saturated_fat_g": 5.0},
        }) + "\n",
        encoding="utf-8",
    )
    return tmp_path


@pytest.fixture
def market_client(snapshots_dir: Path) -> TestClient:
    return TestClient(
        create_app(
            WebConfig(
                dataset_path=SAMPLES,
                snapshots_dir=snapshots_dir,
                rate_limit="10000/minute",
            )
        )
    )


def test_market_manifest_served(market_client: TestClient):
    with market_client:
        resp = market_client.get("/api/bi/market/manifest")
    assert resp.status_code == 200
    body = resp.json()
    assert body["kind"] == "market"
    assert body["product_count"] == 10
    assert body["moh_thresholds_per_100g"]["sugars_g"] == 22.5


def test_each_market_view_round_trips(market_client: TestClient):
    with market_client:
        for view in sorted(MARKET_VIEWS):
            resp = market_client.get(f"/api/bi/market/{view}")
            assert resp.status_code == 200, view
            assert resp.headers["content-type"].startswith("application/json")
            # Response is well-formed JSON.
            body = resp.json()
            assert isinstance(body, dict)


def test_unknown_market_view_is_404(market_client: TestClient):
    with market_client:
        for bad in ("market_nonexistent", "..", "manifest.json"):
            resp = market_client.get(f"/api/bi/market/{bad}")
            assert resp.status_code == 404, bad


def test_market_etag_and_304_round_trip(market_client: TestClient):
    with market_client:
        first = market_client.get("/api/bi/market/manifest")
        etag = first.headers.get("etag")
        assert etag and etag.startswith('"') and etag.endswith('"')
        second = market_client.get("/api/bi/market/manifest", headers={"If-None-Match": etag})
    assert second.status_code == 304
    assert second.content == b""


def test_market_endpoint_sets_cacheable_headers(market_client: TestClient):
    with market_client:
        resp = market_client.get("/api/bi/market/market_category_summary")
    headers = {k.lower(): v for k, v in resp.headers.items()}
    cc = headers.get("cache-control", "")
    assert "public" in cc and "max-age=" in cc
    assert headers.get("x-content-type-options") == "nosniff"


def test_observability_views_untouched_by_market_routes(market_client: TestClient):
    """Confirm the Data Observability endpoints still 404 cleanly when
    their snapshots are missing — adding Market routes must not break
    the existing allow-list dispatch."""
    with market_client:
        for view in ("v_bi_operational", "v_bi_coverage"):
            resp = market_client.get(f"/api/bi/{view}")
            assert resp.status_code == 404  # no user-telemetry snapshots in this fixture


def test_market_snapshot_never_exposes_raw_text(market_client: TestClient):
    """Adversarial scan — the Market payload is public but should still
    carry no `raw_text` / `normalized_text` columns (those are telemetry
    concepts, not public-catalogue ones)."""
    with market_client:
        resp = market_client.get("/api/bi/market/market_top_offenders")
    body = resp.text
    assert "raw_text" not in body
    assert "normalized_text" not in body
    assert "sample_raw_text" not in body
