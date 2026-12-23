import pytest

from ingredientguard.normalize import (
    e_number_fallbacks,
    find_e_number,
    normalize_text,
    parse_percent,
    singularize_phrase,
    strip_qualifiers,
)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("  SUGAR ", "sugar"),
        ("Crème Fraîche", "creme fraiche"),
        ("Natural Flavourings*", "natural flavorings"),
        ("Yoghurt", "yogurt"),
        ("Whole-Wheat Flour (62%)", "whole wheat flour"),
        ("Mono- and Diglycerides", "mono and diglycerides"),
        ("Cow's milk", "cows milk"),
        ("Soya lecithin", "soy lecithin"),
        ("Wholegrain oats", "whole grain oats"),
    ],
)
def test_normalize_text(raw, expected):
    assert normalize_text(raw) == expected


@pytest.mark.parametrize(
    "raw, code",
    [
        ("E330", "E330"),
        ("e 330", "E330"),
        ("E-471", "E471"),
        ("INS 330", "E330"),
        ("colour E150d", "E150d"),
        ("E160a(ii)", "E160a(ii)"),
        ("E 1442", "E1442"),
    ],
)
def test_find_e_number(raw, code):
    assert find_e_number(raw)[0] == code


@pytest.mark.parametrize("raw", ["vitamin E 100mg", "type 100", "free", "be330x", "sugar"])
def test_find_e_number_rejects_non_codes(raw):
    assert find_e_number(raw) is None


def test_e_number_fallbacks():
    assert e_number_fallbacks("E160a(ii)") == ["E160a(ii)", "E160a", "E160"]
    assert e_number_fallbacks("E330") == ["E330"]


def test_percent_parsing():
    assert parse_percent("hazelnuts 13%") == 13.0
    assert parse_percent("cocoa (8,7 %)") == 8.7
    assert parse_percent("sugar") is None
    assert parse_percent("150%") is None


def test_qualifiers_and_singular():
    assert strip_qualifiers("organic cane sugar") == "cane sugar"
    assert strip_qualifiers("bht for freshness") == "bht"
    assert singularize_phrase("roasted almonds") == "roasted almond"
    assert singularize_phrase("molasses") == "molasses"
    assert singularize_phrase("berries") == "berry"
