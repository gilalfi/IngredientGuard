"""Parity: the HTTP wrapper and the direct in-process call must produce
byte-identical core fields for every product fixture."""
from __future__ import annotations

from pathlib import Path

import pytest

from ingredientguard.analyze import AnalysisOptions, analyze_text
from ingredientguard.matcher import DEFAULT_THRESHOLD
from ingredientguard.product_input import load_input_file
from ingredientguard.scoring import HealthProfile
from ingredientguard.store import DatasetStore

from tests.conftest import PRODUCTS, SAMPLES

PRODUCT_FIXTURES = sorted(
    p for p in PRODUCTS.iterdir() if p.suffix in (".json", ".ingredients", ".md")
)


@pytest.fixture(scope="module")
def direct_store() -> DatasetStore:
    return DatasetStore.load(SAMPLES)


def _direct_report(store: DatasetStore, text: str) -> dict:
    options = AnalysisOptions(threshold=DEFAULT_THRESHOLD, profile=HealthProfile(), locale="auto")
    return analyze_text(text, store, options)


@pytest.mark.parametrize("fixture", PRODUCT_FIXTURES, ids=lambda p: p.name)
def test_api_parity_against_direct_analyze(app_client, direct_store, fixture: Path) -> None:
    text, _info, _source = load_input_file(str(fixture))
    direct = _direct_report(direct_store, text)
    resp = app_client.post("/api/analyze", json={"text": text})
    assert resp.status_code == 200, resp.text
    api = resp.json()
    # Core determinism-sensitive fields must be byte-identical.
    assert api["engine"]["fingerprint"] == direct["engine"]["fingerprint"]
    assert api["score"] == direct["score"]
    assert api["grade"] == direct["grade"]
    assert api["summary"]["coverage"] == direct["summary"]["coverage"]
    assert [b["key"] for b in api["breakdown"]] == [b["key"] for b in direct["breakdown"]]
    assert [b["points"] for b in api["breakdown"]] == [b["points"] for b in direct["breakdown"]]


def test_ten_identical_requests_share_a_fingerprint(app_client) -> None:
    payload = {"text": "sugar, palm oil, salt"}
    fingerprints = {
        app_client.post("/api/analyze", json=payload).json()["engine"]["fingerprint"]
        for _ in range(10)
    }
    assert len(fingerprints) == 1


def test_profile_passes_through_and_affects_score(app_client) -> None:
    text = "sugar, palm oil, salt"
    balanced = app_client.post("/api/analyze", json={"text": text}).json()
    strict = app_client.post(
        "/api/analyze",
        json={"text": text, "profile": {"strictness": "strict"}},
    ).json()
    assert strict["settings"]["profile"]["strictness"] == "strict"
    # Strict multiplier is heavier than balanced (×1.25 vs ×1.0), so penalties are larger.
    assert strict["score"] <= balanced["score"]


def test_invalid_profile_strictness_returns_400(app_client) -> None:
    resp = app_client.post(
        "/api/analyze",
        json={"text": "sugar", "profile": {"strictness": "bogus"}},
    )
    assert resp.status_code == 400
    assert "strictness" in resp.json()["detail"].lower()


def test_empty_or_whitespace_text_rejected(app_client) -> None:
    resp = app_client.post("/api/analyze", json={"text": ""})
    assert resp.status_code == 422  # pydantic min_length
