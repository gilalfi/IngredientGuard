from ingredientguard.analyze import AnalysisOptions, analyze_text
from ingredientguard.ingest.off_taxonomy import ingest_off, parse_taxonomy
from ingredientguard.ingest.usda_fdc import ingest_usda

from conftest import FIXTURES


def test_parse_taxonomy_blocks():
    entries = parse_taxonomy((FIXTURES / "off_ingredients_sample.txt").read_text(encoding="utf-8"))
    by_id = {e.id: e for e in entries}
    assert "en:sugar" in by_id
    assert by_id["en:cane-sugar"].parents == ["en:sugar"]
    assert by_id["en:sugar"].names["en"][:2] == ["sugar", "sucrose"]
    assert by_id["en:sugar"].props["wikidata:en"] == "Q11002"


def test_off_ingest_derives_tiers_from_ancestors():
    store = ingest_off(str(FIXTURES / "off_ingredients_sample.txt"), str(FIXTURES / "off_additives_sample.txt"))
    cane = store.entries["en:cane-sugar"]
    assert cane.nova == 2 and "added_sugar" in cane.flags
    assert "trans_fat" in store.entries["en:partially-hydrogenated-soybean-oil"].flags
    assert store.entries["en:mystery-powder"].flags == ("heuristic_nova",)
    e322 = store.entries["E322"]
    assert e322.name == "Lecithins" and e322.function == "emulsifier" and e322.nova == 4
    assert store.entries["E951"].risk == "high"
    assert store.entries["E330"].risk == "unrated"


def test_off_ingested_store_is_usable_for_analysis():
    store = ingest_off(str(FIXTURES / "off_ingredients_sample.txt"), str(FIXTURES / "off_additives_sample.txt"))
    report = analyze_text("raw cane sugar, E322, mystery powder", store, AnalysisOptions())
    assert report["summary"]["unmatched"] == 0


def test_usda_ingest_maps_categories():
    store = ingest_usda(str(FIXTURES / "usda_food.csv"), str(FIXTURES / "usda_food_category.csv"),
                        data_types=["foundation_food", "sr_legacy_food"])
    assert "fdc:9999" not in store.entries  # branded food filtered by data_type
    flour = store.entries["fdc:1001"]
    assert flour.nova == 1 and "whole_grain" in flour.flags
    assert store.resolve_alias("whole grain wheat flour")[0].id == "fdc:1001"
    assert store.entries["fdc:1004"].category == "egg"
    assert "sodium" in store.entries["fdc:1005"].flags
