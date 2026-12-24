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
    from app.main import create_app

    REPO_ROOT = Path(__file__).resolve().parents[3]
    SAMPLES = REPO_ROOT / "data" / "samples"
    PRODUCTS = SAMPLES / "products"

    @pytest.fixture(scope="module")
    def web_config() -> WebConfig:
        return WebConfig(dataset_path=SAMPLES)

    @pytest.fixture(scope="module")
    def app_client(web_config: WebConfig):
        app = create_app(web_config)
        # `with TestClient(app)` drives startup/shutdown, so the dataset is
        # loaded exactly once per module (mirroring a real uvicorn worker).
        with TestClient(app) as client:
            yield client
else:
    # Dummies so static imports in test files don't crash collection; these
    # names are only accessed inside tests that are gated out above.
    REPO_ROOT = Path(__file__).resolve().parents[3]
    SAMPLES = REPO_ROOT / "data" / "samples"
    PRODUCTS = SAMPLES / "products"
