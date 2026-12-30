"""Sprint 3: /api/analyze accepts an optional `barcode` (OFF lookup)
and enriches the response with Israel MoH 2026 red-sticker labels
derived from per-100g/100mL nutriments."""
from __future__ import annotations

from fastapi.testclient import TestClient

import ingredientguard.product_input as product_input
from app.analyze import MOH_THRESHOLDS, _compute_moh_labels
from app.config import WebConfig
from app.main import create_app
from ingredientguard.errors import NetworkError
from ingredientguard.product_input import ProductInfo

from tests.conftest import SAMPLES


def _client() -> TestClient:
    return TestClient(create_app(WebConfig(dataset_path=SAMPLES, rate_limit="10000/minute")))


# ---------- validation ----------


def test_rejects_request_without_text_or_barcode():
    client = _client()
    with client:
        resp = client.post("/api/analyze", json={})
    assert resp.status_code == 422


def test_barcode_regex_validated():
    client = _client()
    with client:
        resp = client.post("/api/analyze", json={"barcode": "abc"})
    assert resp.status_code == 422
    with client:
        resp = client.post("/api/analyze", json={"barcode": "123"})  # too short
    assert resp.status_code == 422


# ---------- barcode happy path ----------


def test_barcode_hits_fetch_barcode_and_populates_product_info(monkeypatch):
    client = _client()
    calls: list[str] = []

    def fake_fetch(code, timeout=10.0, opener=None):  # noqa: ARG001
        calls.append(code)
        info = ProductInfo(
            name="Sample snack",
            category=None,
            barcode=code,
            nutriments={
                "sugars_100g": 30.0,       # > MoH sugar threshold
                "salt_100g": 0.2,          # < salt threshold
                "saturated-fat_100g": 1.1,  # < sat-fat threshold
            },
        )
        return "sugar, palm oil, salt", info

    monkeypatch.setattr(product_input, "fetch_barcode", fake_fetch)
    import app.analyze as analyze_module

    monkeypatch.setattr(analyze_module, "fetch_barcode", fake_fetch)

    with client:
        resp = client.post("/api/analyze", json={"barcode": "1234567890123"})
    assert resp.status_code == 200, resp.text
    assert calls == ["1234567890123"]
    report = resp.json()
    assert report["input"]["name"] == "Sample snack"
    assert report["input"]["barcode"] == "1234567890123"
    labels = report.get("moh_labels")
    assert labels is not None and len(labels) == 1
    assert labels[0]["nutrient"] == "sugar"
    assert labels[0]["threshold_g_100"] == MOH_THRESHOLDS["sugar"][1]
    assert labels[0]["value_g_100"] == 30.0


def test_barcode_network_error_maps_to_502(monkeypatch):
    client = _client()

    def fake_fetch(code, timeout=10.0, opener=None):  # noqa: ARG001
        raise NetworkError("OFF unreachable", hint="try again later")

    import app.analyze as analyze_module

    monkeypatch.setattr(analyze_module, "fetch_barcode", fake_fetch)
    with client:
        resp = client.post("/api/analyze", json={"barcode": "1234567890123"})
    assert resp.status_code == 502
    assert "unreachable" in resp.json()["detail"].lower()


def test_text_wins_when_both_text_and_barcode_present():
    client = _client()
    with client:
        resp = client.post(
            "/api/analyze",
            json={"text": "sugar, palm oil", "barcode": "1234567890123"},
        )
    # barcode isn't consulted when text is present — proven by the
    # 200 even though we never mocked fetch_barcode.
    assert resp.status_code == 200
    report = resp.json()
    assert report["input"]["text"] == "sugar, palm oil"
    assert report["input"].get("barcode") in (None, "")


# ---------- MoH label derivation ----------


def test_moh_labels_returns_none_when_no_nutriments():
    assert _compute_moh_labels(None) is None
    assert _compute_moh_labels({}) is None
    assert _compute_moh_labels("not a dict") is None  # type: ignore[arg-type]


def test_moh_labels_empty_list_when_values_present_but_clean():
    labels = _compute_moh_labels({
        "sugars_100g": 5.0,
        "salt_100g": 0.5,
        "saturated-fat_100g": 1.0,
    })
    # Empty list means "we checked; nothing crosses". `None` reserved
    # for the no-data path.
    assert labels == []


def test_moh_labels_flag_every_nutrient_that_crosses():
    labels = _compute_moh_labels({
        "sugars_100g": 30.0,
        "salt_100g": 2.0,
        "saturated-fat_100g": 8.0,
    })
    assert labels is not None
    nutrients = sorted(label["nutrient"] for label in labels)
    assert nutrients == ["salt", "saturated_fat", "sugar"]


def test_moh_labels_coerce_strings_to_floats():
    labels = _compute_moh_labels({"sugars_100g": "22.5"})
    assert labels is not None and len(labels) == 1
    assert labels[0]["value_g_100"] == 22.5


def test_moh_labels_ignore_non_numeric_values():
    labels = _compute_moh_labels({"sugars_100g": "not-a-number"})
    assert labels is None  # no usable values at all


# ---------- text path end-to-end: moh_labels absent when OFF lacks nutriments ----------


def test_text_path_omits_moh_labels_when_product_has_no_nutriments():
    client = _client()
    with client:
        resp = client.post("/api/analyze", json={"text": "sugar, palm oil, salt"})
    assert resp.status_code == 200
    # Raw text has no nutriments → moh_labels absent (None path).
    assert "moh_labels" not in resp.json()
