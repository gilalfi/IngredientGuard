"""Hebrew / RTL handling parity: the API picks up the Hebrew locale from
`locale=auto` just like the extension and CLI do, and the report's
`input.direction` is `"rtl"`."""
from __future__ import annotations

from ingredientguard.product_input import load_input_file

from tests.conftest import PRODUCTS


def test_hebrew_fixture_detects_locale_and_direction(app_client) -> None:
    fixture = PRODUCTS / "hebrew-whole-wheat-crackers.ingredients"
    text, _info, _source = load_input_file(str(fixture))
    resp = app_client.post("/api/analyze", json={"text": text, "locale": "auto"})
    assert resp.status_code == 200, resp.text
    report = resp.json()
    assert report["input"]["direction"] == "rtl"
    assert "he" in report["settings"]["locales"]
    # The Hebrew whole-wheat-crackers fixture should match cleanly (no
    # unmatched items); the extension's Hebrew integration test pins this.
    assert report["summary"]["unmatched"] == 0


def test_hebrew_hazelnut_spread_fires_sugar_fat_dominant_alert(app_client) -> None:
    fixture = PRODUCTS / "hebrew-hazelnut-cocoa-spread.ingredients"
    text, _info, _source = load_input_file(str(fixture))
    resp = app_client.post("/api/analyze", json={"text": text, "locale": "auto"})
    assert resp.status_code == 200, resp.text
    report = resp.json()
    assert report["input"]["direction"] == "rtl"
    alert_ids = {a["id"] for a in report["alerts"]}
    assert "sugar_fat_dominant" in alert_ids


def test_explicit_locale_en_disables_hebrew_table(app_client) -> None:
    fixture = PRODUCTS / "hebrew-whole-wheat-crackers.ingredients"
    text, _info, _source = load_input_file(str(fixture))
    resp = app_client.post("/api/analyze", json={"text": text, "locale": "en"})
    assert resp.status_code == 200
    report = resp.json()
    # With Hebrew table disabled, every Hebrew term goes UNMATCHED.
    assert report["summary"]["unmatched"] >= 1
    assert "he" not in report["settings"]["locales"]
