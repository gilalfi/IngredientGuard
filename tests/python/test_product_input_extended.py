"""Extended OFF parsing: `ingredients_text_he`, `nutriments`, `serving_size`."""
from __future__ import annotations

from ingredientguard.product_input import ProductInfo, _extract_nutriments, product_from_json


def test_ingredients_text_he_used_when_other_locales_missing():
    text, info = product_from_json({
        "code": "123",
        "product_name": "חטיף שוקולד",
        "ingredients_text_he": "רכיבים: קמח חיטה, סוכר, מלח",
    })
    assert "קמח חיטה" in text
    assert info.name == "חטיף שוקולד"
    assert info.barcode == "123"


def test_english_still_wins_over_hebrew_when_both_present():
    text, _info = product_from_json({
        "ingredients_text_en": "Ingredients: wheat flour, sugar, salt",
        "ingredients_text_he": "רכיבים: קמח חיטה, סוכר, מלח",
    })
    assert "wheat flour" in text
    assert "קמח חיטה" not in text


def test_nutriments_extracted_with_subset_and_floats():
    _text, info = product_from_json({
        "ingredients_text": "sugar, salt",
        "nutriments": {
            "energy-kcal_100g": "450",
            "fat_100g": 12.5,
            "saturated-fat_100g": 6,
            "sugars_100g": 32,
            "salt_100g": 0.9,
            "totally_unknown_field": 999,  # ignored
        },
    })
    assert info.nutriments is not None
    assert info.nutriments["energy-kcal_100g"] == 450.0
    assert info.nutriments["fat_100g"] == 12.5
    assert info.nutriments["saturated-fat_100g"] == 6.0
    assert info.nutriments["sugars_100g"] == 32.0
    assert info.nutriments["salt_100g"] == 0.9
    assert "totally_unknown_field" not in info.nutriments


def test_nutriments_none_when_no_numeric_values():
    _text, info = product_from_json({
        "ingredients_text": "sugar",
        "nutriments": {"energy-kcal_100g": "not-a-number", "fat_100g": None},
    })
    assert info.nutriments is None


def test_nutriments_none_when_key_absent():
    _text, info = product_from_json({"ingredients_text": "sugar"})
    assert info.nutriments is None


def test_serving_size_pass_through():
    _text, info = product_from_json({
        "ingredients_text": "sugar",
        "serving_size": "  30 g (2 cookies)  ",
    })
    assert info.serving_size == "30 g (2 cookies)"


def test_serving_size_blank_becomes_none():
    _text, info = product_from_json({"ingredients_text": "sugar", "serving_size": "  "})
    assert info.serving_size is None


def test_product_info_to_dict_includes_new_fields():
    info = ProductInfo(
        name="x",
        category=None,
        barcode=None,
        nutriments={"fat_100g": 1.0, "sugars_100g": 2.0},
        serving_size="30 g",
    )
    as_dict = info.to_dict()
    assert as_dict["nutriments"] == {"fat_100g": 1.0, "sugars_100g": 2.0}
    assert as_dict["serving_size"] == "30 g"


def test_extract_nutriments_rejects_non_dict():
    assert _extract_nutriments(None) is None
    assert _extract_nutriments("not a dict") is None
    assert _extract_nutriments(42) is None


def test_off_product_url_requests_new_fields():
    """The URL template must ask OFF for the new fields; otherwise OFF
    returns a partial response and `nutriments` / `serving_size` / the
    Hebrew text won't populate."""
    from ingredientguard.product_input import OFF_PRODUCT_URL

    for field in ("ingredients_text_he", "nutriments", "serving_size"):
        assert field in OFF_PRODUCT_URL
