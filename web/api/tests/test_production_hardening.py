"""Production hardening added in ADR-0001 PR W9: CORS allow-list, CSP /
HSTS / Permissions-Policy headers, and config parsing from env vars."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import WebConfig, load_config
from app.main import create_app

from tests.conftest import SAMPLES


def _client(**overrides) -> TestClient:
    cfg = WebConfig(
        dataset_path=SAMPLES,
        rate_limit="10000/minute",
        **overrides,
    )
    return TestClient(create_app(cfg))


# ---------- CORS ----------


def test_default_allowed_origins_is_empty_so_browser_origin_is_rejected():
    client = _client()
    with client:
        resp = client.options(
            "/api/analyze",
            headers={
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
    # With no allow-list, FastAPI/Starlette doesn't install CORS middleware
    # at all, so the OPTIONS lands on a route that doesn't exist for that
    # verb and returns 405 — and critically, there is no
    # Access-Control-Allow-Origin header.
    assert resp.status_code in (400, 405, 404)
    assert "access-control-allow-origin" not in {k.lower() for k in resp.headers.keys()}


def test_allow_listed_origin_passes_preflight():
    client = _client(allowed_origins=("https://ingredientguard.app",))
    with client:
        resp = client.options(
            "/api/analyze",
            headers={
                "Origin": "https://ingredientguard.app",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
    assert resp.status_code == 200
    assert resp.headers.get("access-control-allow-origin") == "https://ingredientguard.app"
    allow_methods = resp.headers.get("access-control-allow-methods", "")
    assert "POST" in allow_methods


def test_unknown_origin_is_denied_even_when_allow_list_present():
    client = _client(allowed_origins=("https://ingredientguard.app",))
    with client:
        resp = client.options(
            "/api/analyze",
            headers={
                "Origin": "https://evil.example",
                "Access-Control-Request-Method": "POST",
                "Access-Control-Request-Headers": "content-type",
            },
        )
    assert resp.status_code in (400, 403)
    assert "access-control-allow-origin" not in {k.lower() for k in resp.headers.keys()}


# ---------- Security headers on /api/* ----------


def test_api_responses_carry_csp_permissions_policy_and_referrer_policy():
    client = _client()
    with client:
        resp = client.post("/api/analyze", json={"text": "sugar"})
    assert resp.status_code == 200
    headers = {k.lower(): v for k, v in resp.headers.items()}
    assert "content-security-policy" in headers
    assert "default-src 'none'" in headers["content-security-policy"]
    assert "frame-ancestors 'none'" in headers["content-security-policy"]
    assert headers.get("permissions-policy", "").startswith("accelerometer=")
    assert headers.get("referrer-policy") == "no-referrer"
    # /api/analyze is non-cacheable.
    assert headers.get("cache-control") == "no-store"


def test_csp_report_only_mode_switches_header_name():
    client = _client(csp_mode="report-only")
    with client:
        resp = client.post("/api/analyze", json={"text": "sugar"})
    headers = {k.lower(): v for k, v in resp.headers.items()}
    assert "content-security-policy-report-only" in headers
    assert "content-security-policy" not in headers


def test_hsts_emitted_when_x_forwarded_proto_is_https():
    client = _client()
    with client:
        resp = client.post(
            "/api/analyze",
            json={"text": "sugar"},
            headers={"X-Forwarded-Proto": "https"},
        )
    headers = {k.lower(): v for k, v in resp.headers.items()}
    assert "strict-transport-security" in headers
    assert "max-age=31536000" in headers["strict-transport-security"]


def test_hsts_absent_for_plain_http():
    client = _client()
    with client:
        resp = client.post("/api/analyze", json={"text": "sugar"})
    headers = {k.lower(): v for k, v in resp.headers.items()}
    assert "strict-transport-security" not in headers


def test_healthz_is_not_under_api_and_has_no_security_hardening():
    client = _client()
    with client:
        resp = client.get("/healthz")
    headers = {k.lower(): v for k, v in resp.headers.items()}
    # Healthz is intentionally outside /api/* so our load balancer /
    # uptime monitor doesn't see noisy CSP on a simple liveness probe.
    assert resp.status_code == 200
    assert "content-security-policy" not in headers


# ---------- config parsing ----------


def test_load_config_parses_comma_separated_origins(monkeypatch):
    monkeypatch.setenv(
        "INGREDIENTGUARD_WEB_ORIGINS",
        "https://ingredientguard.app, https://staging.ingredientguard.app , ",
    )
    cfg = load_config()
    assert cfg.allowed_origins == (
        "https://ingredientguard.app",
        "https://staging.ingredientguard.app",
    )


def test_load_config_defaults_to_empty_origin_list(monkeypatch):
    monkeypatch.delenv("INGREDIENTGUARD_WEB_ORIGINS", raising=False)
    cfg = load_config()
    assert cfg.allowed_origins == ()


def test_load_config_reads_csp_mode(monkeypatch):
    monkeypatch.setenv("INGREDIENTGUARD_CSP_MODE", "report-only")
    assert load_config().csp_mode == "report-only"
    monkeypatch.setenv("INGREDIENTGUARD_CSP_MODE", "ENFORCE")
    assert load_config().csp_mode == "enforce"
    monkeypatch.setenv("INGREDIENTGUARD_CSP_MODE", "garbage")
    assert load_config().csp_mode == "enforce"


# ---------- bi endpoint still cacheable + still nosniff after W9 ----------


def test_bi_manifest_still_cacheable_with_prod_headers(tmp_path):
    (tmp_path / "manifest.json").write_text('{"schema_version": 1}\n', encoding="utf-8")
    client = _client(snapshots_dir=tmp_path)
    with client:
        resp = client.get("/api/bi/manifest")
    headers = {k.lower(): v for k, v in resp.headers.items()}
    assert resp.status_code == 200
    # BI endpoint sets its own Cache-Control (public, max-age), the
    # security-headers middleware does not override it.
    assert "public" in headers.get("cache-control", "")
    assert headers.get("x-content-type-options") == "nosniff"
    assert "content-security-policy" in headers
