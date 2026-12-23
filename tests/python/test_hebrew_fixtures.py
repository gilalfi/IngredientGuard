"""End-to-end checks on the Hebrew sample labels in data/samples/products/hebrew-*.ingredients.

They are `.ingredients` files on purpose: the alternatives catalog and the English regression tests use
`products/*.json`, so these fixtures cannot change any English result.
"""
import json

import pytest

from ingredientguard.analyze import text_direction
from ingredientguard.product_input import load_input_file

from conftest import PRODUCTS

SPREAD = PRODUCTS / "hebrew-hazelnut-cocoa-spread.ingredients"
CRACKERS = PRODUCTS / "hebrew-whole-wheat-crackers.ingredients"


@pytest.fixture(scope="module")
def reports(store):
    from ingredientguard.analyze import AnalysisOptions, analyze_text

    from conftest import SAMPLES

    out = {}
    for path in (SPREAD, CRACKERS):
        text, info, source = load_input_file(path)
        out[path.name] = analyze_text(text, store, AnalysisOptions.for_dataset(SAMPLES), info, source)
    return out


def test_fixtures_are_not_in_the_json_catalog():
    assert SPREAD.suffix == CRACKERS.suffix == ".ingredients"


@pytest.mark.parametrize("name", [SPREAD.name, CRACKERS.name])
def test_hebrew_locale_detected_and_fully_matched(reports, name):
    r = reports[name]
    assert r["settings"]["locales"] == ["en", "he"]
    assert r["input"]["direction"] == "rtl"
    assert r["summary"]["unmatched"] == 0 and r["summary"]["coverage"] == 1.0
    text = r["input"]["text"]
    for row in r["ingredients"]:
        assert text[row["start"]:row["end"]] == row["raw"]
        if row["scored"]:
            assert row["method"] == "locale_synonym"


def test_spread_parsing_matching_and_alert(reports):
    r = reports[SPREAD.name]
    leaves = [(row["raw"], row["entry"]["id"]) for row in r["ingredients"] if row["scored"]]
    assert leaves == [
        ("סוכר", "ig:sugar"), ("שמן דקלים", "ig:palm-oil"), ("אגוזי לוז (13%)", "ig:hazelnuts"),
        ("אבקת חלב רזה", "ig:milk-powder"), ("אבקת קקאו", "ig:cocoa-powder"),
        ("לציטין סויה", "E322"), ("ונילין", "ig:vanillin"),
    ]
    hazelnut = next(row for row in r["ingredients"] if row["raw"].startswith("אגוזי לוז"))
    assert hazelnut["percent"] == 13.0
    emulsifier = next(row for row in r["ingredients"] if row["raw"].startswith("מתחלב"))
    assert emulsifier["status"] == "CLASS"
    assert r["statements"] == ["עלול להכיל בוטנים ושקדים"]
    assert [a["id"] for a in r["alerts"]] == ["sugar_fat_dominant"]
    assert r["grade"] in ("D", "E")


def test_crackers_score_well_without_alerts(reports):
    r = reports[CRACKERS.name]
    assert r["alerts"] == []
    assert r["grade"] == "A"
    assert r["statements"] == ["מיוצר במפעל המעבד שומשום"]
    assert r["score"] > reports[SPREAD.name]["score"]


def test_hebrew_reports_are_deterministic(store):
    from ingredientguard.analyze import AnalysisOptions, analyze_text

    text = load_input_file(SPREAD)[0]
    a = analyze_text(text, store, AnalysisOptions())
    b = analyze_text(text, store, AnalysisOptions())
    assert json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(b, sort_keys=True, ensure_ascii=False)


@pytest.mark.parametrize("text, direction", [
    ("רכיבים: סוכר", "rtl"),
    ("12% סוכר", "rtl"),     # digits are weak; first strong character is Hebrew
    ("E330, סוכר", "ltr"),   # Latin "E" is the first strong character
    ("sugar, salt", "ltr"),
    ("12%, 3", "ltr"),       # no strong character: default ltr
])
def test_text_direction_first_strong_character(text, direction):
    assert text_direction(text) == direction
