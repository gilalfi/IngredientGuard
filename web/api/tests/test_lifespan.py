"""Lifespan guarantees: the dataset is loaded exactly once per worker and
served from `app.state.store` across every subsequent request."""
from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import WebConfig
from app.main import create_app
from ingredientguard.store import DatasetStore

from tests.conftest import SAMPLES


def test_dataset_is_loaded_once_per_worker(monkeypatch) -> None:
    calls = {"n": 0}
    real_load = DatasetStore.load

    @classmethod
    def counting_load(cls, path, *args, **kwargs):
        calls["n"] += 1
        return real_load(path, *args, **kwargs)

    monkeypatch.setattr(DatasetStore, "load", counting_load)
    app = create_app(WebConfig(dataset_path=SAMPLES))
    # The `with` block drives `startup` + `shutdown`, so DatasetStore.load is
    # called once during startup and never again during request handling.
    with TestClient(app) as client:
        before = calls["n"]
        assert before == 1, f"expected one load during startup, got {before}"
        for _ in range(50):
            r = client.post("/api/analyze", json={"text": "sugar, salt"})
            assert r.status_code == 200
        assert calls["n"] == before, (
            f"DatasetStore.load was called {calls['n'] - before} extra time(s) "
            "during request handling; it must only run in lifespan"
        )


def test_same_store_object_served_across_requests(app_client) -> None:
    first_store_id = id(app_client.app.state.store)
    for _ in range(25):
        resp = app_client.post("/api/analyze", json={"text": "sugar"})
        assert resp.status_code == 200
    assert id(app_client.app.state.store) == first_store_id


def test_healthz_reports_engine_and_dataset_version(app_client) -> None:
    resp = app_client.get("/healthz")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["engine"] == "ingredientguard"
    assert body["engine_version"]
    assert body["dataset_version"]


def test_no_openapi_or_docs_surface(app_client) -> None:
    for path in ("/openapi.json", "/docs", "/redoc"):
        resp = app_client.get(path)
        assert resp.status_code == 404, f"{path} should be closed; got {resp.status_code}"
