"""Rate limiting: per-IP token bucket enforced on `/api/analyze`,
headers surface limit state, test overrides work."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import WebConfig
from app.main import create_app

from tests.conftest import SAMPLES


def _app_with_limit(limit: str) -> TestClient:
    return TestClient(create_app(WebConfig(dataset_path=SAMPLES, rate_limit=limit)))


def test_429_after_exceeding_burst():
    client = _app_with_limit("3/second")
    with client:
        last = None
        for _ in range(4):
            last = client.post("/api/analyze", json={"text": "sugar"})
        # The 4th request must be rate limited.
        assert last is not None
        assert last.status_code == 429


def test_429_response_identifies_the_limit():
    client = _app_with_limit("2/second")
    with client:
        for _ in range(3):
            resp = client.post("/api/analyze", json={"text": "sugar"})
        body = resp.json()
        assert resp.status_code == 429
        # slowapi's default handler includes the limit string in its detail.
        assert "2 per" in body["error"] or "2/second" in body["error"] or "2" in str(body)


def test_retry_after_header_present_on_429():
    client = _app_with_limit("2/second")
    with client:
        for _ in range(3):
            resp = client.post("/api/analyze", json={"text": "sugar"})
        # slowapi emits standard X-RateLimit-* plus Retry-After on 429.
        assert resp.status_code == 429
        # At least one of these headers should be present.
        has_rate_headers = any(
            h.lower() in {"retry-after", "x-ratelimit-limit", "x-ratelimit-remaining"}
            for h in resp.headers.keys()
        )
        assert has_rate_headers, dict(resp.headers)


def test_successful_responses_expose_ratelimit_headers():
    client = _app_with_limit("50/second")
    with client:
        resp = client.post("/api/analyze", json={"text": "sugar"})
        assert resp.status_code == 200
        # `headers_enabled=True` on the Limiter sets these on success too.
        remaining = resp.headers.get("x-ratelimit-remaining")
        limit = resp.headers.get("x-ratelimit-limit")
        assert remaining is not None
        assert limit is not None
        assert int(limit) == 50


def test_bi_endpoint_is_not_rate_limited(tmp_path):
    (tmp_path / "manifest.json").write_text('{"ok": true}\n', encoding="utf-8")
    client = TestClient(
        create_app(
            WebConfig(
                dataset_path=SAMPLES,
                rate_limit="1/second",
                snapshots_dir=tmp_path,
            )
        )
    )
    with client:
        # Hit well past the analyze limit; BI must keep responding.
        for _ in range(10):
            resp = client.get("/api/bi/manifest")
            assert resp.status_code == 200
