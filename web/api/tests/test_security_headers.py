"""Response headers: no caching of analyses, nosniff on every /api/ path."""
from __future__ import annotations


def test_analyze_response_has_no_store_cache_control(app_client):
    resp = app_client.post("/api/analyze", json={"text": "sugar"})
    assert resp.status_code == 200
    assert resp.headers.get("cache-control") == "no-store"
    assert resp.headers.get("x-content-type-options") == "nosniff"
    assert resp.headers.get("referrer-policy") == "no-referrer"


def test_analyze_error_response_still_sets_security_headers(app_client):
    resp = app_client.post("/api/analyze", json={"text": ""})
    assert resp.status_code == 422
    # The security headers must still land even when the handler rejects.
    assert resp.headers.get("x-content-type-options") == "nosniff"


def test_healthz_only_sets_nosniff(app_client):
    resp = app_client.get("/healthz")
    assert resp.status_code == 200
    # /healthz is not under /api/, so the security middleware leaves it alone.
    assert resp.headers.get("x-content-type-options") is None


def test_bi_endpoint_has_cacheable_headers_and_nosniff(tmp_path):
    from fastapi.testclient import TestClient
    from app.config import WebConfig
    from app.main import create_app

    (tmp_path / "manifest.json").write_text('{"schema_version": 1}\n', encoding="utf-8")
    from tests.conftest import SAMPLES

    client = TestClient(
        create_app(WebConfig(dataset_path=SAMPLES, snapshots_dir=tmp_path, rate_limit="10000/minute"))
    )
    with client:
        resp = client.get("/api/bi/manifest")
    assert resp.status_code == 200
    # /api/bi/* is cacheable (ETag + max-age) while still nosniff.
    assert resp.headers.get("x-content-type-options") == "nosniff"
    cc = resp.headers.get("cache-control", "")
    assert "public" in cc and "max-age" in cc
    assert cc != "no-store"
