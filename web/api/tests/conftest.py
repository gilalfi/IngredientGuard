"""Shared fixtures + collection gating for the web/api tests.

The main CI pipeline job does not install FastAPI (the engine stays
stdlib-only). When FastAPI / httpx are not importable, we tell pytest to
skip the whole `web/api/tests` directory at collection time via
`collect_ignore_glob` — no `importorskip` noise in every file.

The web-api-ci job does install FastAPI, so there the tests collect and
run normally.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path


def _web_api_deps_available() -> bool:
    return bool(
        importlib.util.find_spec("fastapi")
        and importlib.util.find_spec("httpx")
        and importlib.util.find_spec("slowapi")
    )


collect_ignore_glob: list[str] = []
if not _web_api_deps_available():
    # Skip every test module in this directory when the FastAPI stack isn't
    # installed; let the dedicated web-api CI job cover them.
    collect_ignore_glob = ["test_*.py"]

if _web_api_deps_available():
    import pytest
    from fastapi.testclient import TestClient

    from app.config import WebConfig
    from app.limiter import limiter
    from app.main import create_app

    REPO_ROOT = Path(__file__).resolve().parents[3]
    SAMPLES = REPO_ROOT / "data" / "samples"
    PRODUCTS = SAMPLES / "products"

    @pytest.fixture(autouse=True)
    def _reset_rate_limiter():
        """slowapi's in-memory counters live on the shared Limiter; reset
        them between tests so one case's bursts don't leak into the next."""
        limiter.reset()
        yield
        limiter.reset()

    @pytest.fixture(scope="module")
    def web_config() -> WebConfig:
        # Loose rate limit so parity tests don't trip the limiter while
        # running many back-to-back requests. The dedicated rate-limit
        # tests build their own WebConfig with a tight limit.
        return WebConfig(dataset_path=SAMPLES, rate_limit="10000/minute")

    @pytest.fixture(scope="module")
    def app_client(web_config: WebConfig):
        app = create_app(web_config)
        with TestClient(app) as client:
            yield client
else:
    # Dummies so static imports in test files don't crash collection; these
    # names are only accessed inside tests that are gated out above.
    REPO_ROOT = Path(__file__).resolve().parents[3]
    SAMPLES = REPO_ROOT / "data" / "samples"
    PRODUCTS = SAMPLES / "products"
