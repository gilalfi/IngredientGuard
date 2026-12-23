import json

import pytest

from ingredientguard.errors import InputError
from ingredientguard.product_input import load_input_file
from ingredientguard.scoring import HealthProfile, grade_for, round1

from conftest import PRODUCTS

COOKIES = (PRODUCTS / "choco-sandwich-cookies.json")
YOGURT_TEXT = "Yogurt (milk), sugar, strawberries, cream"


def product_text(name):
    return load_input_file(PRODUCTS / name)[0]


def test_determinism_same_input_same_report(analyze):
    text = product_text("strawberry-yogurt.json")
    a, b = analyze(text), analyze(text)
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)
    assert a["engine"]["fingerprint"] == b["engine"]["fingerprint"]


def test_fingerprint_changes_with_profile(analyze):
    a = analyze(YOGURT_TEXT)
    b = analyze(YOGURT_TEXT, profile={"dairyFreeFocus": True})
    assert a["engine"]["fingerprint"] != b["engine"]["fingerprint"]


def test_score_equals_sum_of_components(analyze):
    for path in sorted(PRODUCTS.glob("*.json")):
        report = analyze(load_input_file(path)[0])
        total = 100 + sum(c["points"] for c in report["breakdown"])
        assert report["score"] == max(0, min(100, int(round1(total) + 0.5)))
        assert 0 <= report["score"] <= 100
        assert report["grade"] == grade_for(report["score"])


def test_reasons_trace_back_to_ingredients(analyze):
    report = analyze(product_text("choco-sandwich-cookies.json"))
    paths = {row["path"] for row in report["ingredients"]}
    for component in report["breakdown"]:
        for reason in component["reasons"]:
            assert reason["path"] is None or reason["path"] in paths


def test_cleaner_products_rank_higher(analyze):
    scores = {p.name: analyze(load_input_file(p)[0])["score"] for p in PRODUCTS.glob("*.json")}
    assert scores["oat-honey-biscuits.json"] > scores["choco-sandwich-cookies.json"]
    assert scores["whole-grain-rye-bread.json"] > scores["white-sandwich-bread.json"]
    assert scores["plain-greek-yogurt.json"] > scores["strawberry-yogurt.json"]
    assert scores["natural-peanut-butter.json"] > scores["hazelnut-cocoa-spread.json"]


def test_dairy_free_focus_penalizes_dairy(analyze):
    base = analyze(YOGURT_TEXT)
    focused = analyze(YOGURT_TEXT, profile={"dairyFreeFocus": True})
    dairy = next(c for c in focused["breakdown"] if c["key"] == "dairy")
    assert dairy["enabled"] and dairy["points"] < 0
    assert focused["score"] < base["score"]


def test_flag_added_sugars_toggle(analyze):
    on = analyze(YOGURT_TEXT)
    off = analyze(YOGURT_TEXT, profile={"flagAddedSugars": False})
    sugars_off = next(c for c in off["breakdown"] if c["key"] == "added_sugars")
    assert not sugars_off["enabled"] and sugars_off["points"] == 0
    assert off["score"] > on["score"]


def test_prefer_minimally_processed_weights_processing(analyze):
    text = product_text("white-sandwich-bread.json")
    on = analyze(text)
    off = analyze(text, profile={"preferMinimallyProcessed": False})
    key = lambda r: next(c["points"] for c in r["breakdown"] if c["key"] == "processing")
    assert key(on) < key(off)


def test_strictness_is_monotonic(analyze):
    text = product_text("strawberry-yogurt.json")
    relaxed, balanced, strict = (analyze(text, profile={"strictness": s})["score"] for s in ("relaxed", "balanced", "strict"))
    assert relaxed >= balanced >= strict
    assert relaxed > strict


def test_invalid_strictness_rejected():
    with pytest.raises(InputError):
        HealthProfile.from_dict({"strictness": "extreme"})


def test_unmatched_adds_bounded_uncertainty(analyze):
    known = analyze("oats, honey")
    unknown = analyze("oats, honey, zorblax extract")
    unc = next(c for c in unknown["breakdown"] if c["key"] == "uncertainty")
    assert unc["points"] < 0 and abs(unc["points"]) <= unc["max"]
    assert unknown["summary"]["unmatched"] == 1
    assert unknown["score"] < known["score"]


def test_neutral_water_does_not_dilute_processing(analyze):
    with_water = analyze("water, sugar, aspartame")
    without = analyze("sugar, aspartame")
    key = lambda r: next(c["points"] for c in r["breakdown"] if c["key"] == "processing")
    assert key(with_water) == key(without)


def test_component_caps_respected(analyze):
    report = analyze("E102, E110, E122, E124, E129, E171, E319, E320, E321, E951, E952, E433")
    additives = next(c for c in report["breakdown"] if c["key"] == "additives")
    assert additives["points"] == -additives["max"]


def test_empty_input_raises(analyze):
    with pytest.raises(InputError):
        analyze("May contain nuts.")
    with pytest.raises(InputError):
        analyze("   ")


def test_threshold_out_of_range(analyze):
    with pytest.raises(InputError):
        analyze("sugar", threshold=0.2)


@pytest.mark.parametrize("score, grade", [(100, "A"), (80, "A"), (79, "B"), (65, "B"), (64, "C"), (50, "C"), (49, "D"), (35, "D"), (34, "E"), (0, "E")])
def test_grade_boundaries(score, grade):
    assert grade_for(score) == grade


def test_alternatives_from_catalog_and_tips(store):
    from ingredientguard.analyze import AnalysisOptions, analyze_text

    from conftest import SAMPLES

    text, info, _ = load_input_file(COOKIES)
    report = analyze_text(text, store, AnalysisOptions.for_dataset(SAMPLES), info)
    names = [p["name"] for p in report["alternatives"]["products"]]
    assert names and all(p["score"] > report["score"] for p in report["alternatives"]["products"])
    assert info.name not in names
    tip_ids = {t["id"] for t in report["alternatives"]["tips"]}
    assert {"palm_oil", "added_sugar", "ultra_processed"} <= tip_ids


def _component(report, key):
    return next(c for c in report["breakdown"] if c["key"] == key)


def test_short_sugar_palm_list_is_not_moderate(analyze):
    report = analyze("sugar, palm oil, citric acid")
    load = _component(report, "sugar_fat_load")
    assert load["points"] < 0
    assert {r["ingredient"] for r in load["reasons"]} == {"sugar", "palm oil"}
    assert report["grade"] in ("D", "E") and report["score"] < 50
    assert report["alerts"][0]["id"] == "sugar_fat_dominant"


def test_sugar_fat_load_respects_threshold_and_profile(analyze):
    assert _component(analyze("oats, honey, butter"), "sugar_fat_load")["points"] == 0
    assert analyze("oats, honey, butter")["alerts"] == []
    on = analyze("sugar, palm oil, citric acid")
    off = analyze("sugar, palm oil, citric acid", profile={"flagAddedSugars": False})
    assert _component(off, "sugar_fat_load")["points"] > _component(on, "sugar_fat_load")["points"]


def test_short_list_bonus_requires_whole_foods(analyze):
    bonus = _component(analyze("sugar, palm oil"), "whole_foods")
    assert bonus["points"] == 0
    assert _component(analyze("almonds, sea salt"), "whole_foods")["points"] > 0


def test_alerts_for_trans_fat_and_high_risk_additives(analyze):
    ids = {a["id"] for a in analyze("oats, shortening, E129")["alerts"]}
    assert {"trans_fat", "high_concern_additives"} <= ids


def test_alerts_are_deterministic(analyze):
    assert analyze("sugar, palm oil, E102")["alerts"] == analyze("sugar, palm oil, E102")["alerts"]
