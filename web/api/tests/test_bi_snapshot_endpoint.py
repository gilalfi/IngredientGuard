"""`GET /api/bi/{view}` + `GET /api/bi/manifest`: serve sanitized snapshots
with strong ETags and 304 Not Modified handling."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.bi import SNAPSHOT_VIEWS
from app.config import WebConfig
from app.main import create_app

from tests.conftest import SAMPLES


@pytest.fixture
def snapshots_dir(tmp_path: Path) -> Path:
    # Write one JSON per allowed view + a manifest; contents don't need to
    # match the real schema, only to be served byte-for-byte.
    for view in SNAPSHOT_VIEWS:
        (tmp_path / f"{view}.json").write_text(
            json.dumps([{"view": view}]) + "\n",
            encoding="utf-8",
        )
    (tmp_path / "manifest.json").write_text(
        json.dumps({"schema_version": 1, "generated_at": "2026-12-24T00:00:00Z"}) + "\n",
        encoding="utf-8",
    )
    return tmp_path


@pytest.fixture
def bi_client(snapshots_dir: Path) -> TestClient:
    return TestClient(
        create_app(
            WebConfig(
                dataset_path=SAMPLES,
                snapshots_dir=snapshots_dir,
                rate_limit="10000/minute",
            )
        )
    )


def test_each_view_returns_its_committed_json(bi_client: TestClient):
    with bi_client:
        for view in sorted(SNAPSHOT_VIEWS):
            resp = bi_client.get(f"/api/bi/{view}")
            assert resp.status_code == 200, view
            assert resp.json() == [{"view": view}]
            assert resp.headers["content-type"].startswith("application/json")


def test_manifest_endpoint_serves_manifest_json(bi_client: TestClient):
    with bi_client:
        resp = bi_client.get("/api/bi/manifest")
    assert resp.status_code == 200
    body = resp.json()
    assert body["schema_version"] == 1
    assert body["generated_at"] == "2026-12-24T00:00:00Z"


def test_unknown_view_is_404(bi_client: TestClient):
    with bi_client:
        resp = bi_client.get("/api/bi/v_bi_nonexistent")
    assert resp.status_code == 404


def test_path_traversal_attempt_is_rejected(bi_client: TestClient):
    with bi_client:
        # The view name goes through an allow-list, not a filesystem lookup.
        for bad in ("..", "../manifest", "manifest.json"):
            resp = bi_client.get(f"/api/bi/{bad}")
            assert resp.status_code == 404


def test_etag_and_304_round_trip(bi_client: TestClient):
    with bi_client:
        first = bi_client.get("/api/bi/manifest")
        assert first.status_code == 200
        etag = first.headers.get("etag")
        assert etag and etag.startswith('"') and etag.endswith('"')
        # Second request with If-None-Match → 304, no body.
        second = bi_client.get("/api/bi/manifest", headers={"If-None-Match": etag})
    assert second.status_code == 304
    assert second.content == b""
    assert second.headers.get("etag") == etag


def test_etag_changes_when_snapshot_file_changes(snapshots_dir: Path, bi_client: TestClient):
    with bi_client:
        before = bi_client.get("/api/bi/manifest").headers["etag"]
        (snapshots_dir / "manifest.json").write_text(
            json.dumps({"schema_version": 2}) + "\n", encoding="utf-8"
        )
        after = bi_client.get("/api/bi/manifest").headers["etag"]
    assert before != after


def test_missing_snapshot_file_is_404(tmp_path: Path):
    # Fresh dir with no files -> every view 404s cleanly.
    client = TestClient(
        create_app(
            WebConfig(
                dataset_path=SAMPLES,
                snapshots_dir=tmp_path,
                rate_limit="10000/minute",
            )
        )
    )
    with client:
        for view in sorted(SNAPSHOT_VIEWS):
            resp = client.get(f"/api/bi/{view}")
            assert resp.status_code == 404, view
        assert client.get("/api/bi/manifest").status_code == 404


def test_cache_headers_on_200_are_public_and_long_lived(bi_client: TestClient):
    with bi_client:
        resp = bi_client.get("/api/bi/v_bi_operational")
    assert resp.status_code == 200
    cc = resp.headers.get("cache-control", "")
    assert "public" in cc
    assert "max-age=" in cc
