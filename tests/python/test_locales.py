import json

import pytest

from ingredientguard.errors import InputError
from ingredientguard.locales import ENGLISH, Locale, LocaleContext, available_locales, load_locale, resolve_locales
from ingredientguard.matcher import match_ingredient
from ingredientguard.normalize import find_e_number
from ingredientguard.parser import iter_leaves, parse_ingredients

from conftest import PRODUCTS

HEBREW = "רכיבים: קמח חיטה מלא, סוכר, שמן דקלים, מתחלב (לציטין סויה), מלח. עלול להכיל אגוזים."


def test_hebrew_table_is_installed_and_auto_detected():
    assert "he" in available_locales()
    assert resolve_locales("auto", HEBREW).codes == ["en", "he"]
    assert resolve_locales("auto", "sugar, salt").codes == ["en"]
    assert resolve_locales("en", HEBREW).codes == ["en"]
    assert resolve_locales("en,he").codes == ["en", "he"]


def test_unknown_or_invalid_locale_is_an_input_error():
    with pytest.raises(InputError):
        resolve_locales("xx")
    with pytest.raises(InputError):
        load_locale("../etc")


def test_hebrew_label_prefix_statement_and_class_label():
    ctx = resolve_locales("he")
    result = parse_ingredients(HEBREW, ctx)
    assert [n.normalized for n in result.items][:3] == ["קמח חיטה מלא", "סוכר", "שמן דקלים"]
    assert result.items[3].role == "class"
    assert result.statements == ["עלול להכיל אגוזים"]
    for node in result.items:
        assert HEBREW[node.start:node.end] == node.raw


def test_hebrew_terms_match_english_dataset(store):
    ctx = resolve_locales("he")
    items = parse_ingredients(HEBREW, ctx).items
    matches = [match_ingredient(n, store, parent=p, ctx=ctx) for n, p in iter_leaves(items)]
    assert [m.entry.id for m in matches] == ["ig:whole-wheat-flour", "ig:sugar", "ig:palm-oil", "E322", "ig:salt"]
    assert {m.method for m in matches} == {"locale_synonym"}


def test_hebrew_qualifier_fallback(store):
    ctx = resolve_locales("he")
    node = parse_ingredients("סוכר אורגני", ctx).items[0]
    assert match_ingredient(node, store, ctx=ctx).entry.id == "ig:sugar"


def test_hebrew_end_to_end_report(analyze):
    report = analyze(HEBREW)
    assert report["settings"]["locales"] == ["en", "he"]
    assert report["summary"]["unmatched"] == 0


def test_without_hebrew_table_terms_stay_unmatched(analyze):
    report = analyze("סוכר, מלח", locale="en")
    assert report["summary"]["unmatched"] == 2


def test_english_reports_unchanged_by_locale_hook(analyze):
    from ingredientguard.product_input import load_input_file

    for path in sorted(PRODUCTS.glob("*.json")):
        text = load_input_file(path)[0]
        auto, english = analyze(text), analyze(text, locale="en")
        assert json.dumps(auto, sort_keys=True) == json.dumps(english, sort_keys=True)


def test_e_number_prefix_hook():
    custom = Locale.from_dict({"e_number_prefixes": ["אי"]}, "zz")
    assert find_e_number("אי 330") is None
    assert find_e_number("אי 330", LocaleContext((custom,)).e_number_prefixes)[0] == "E330"
    assert find_e_number("E 330", ENGLISH.e_number_prefixes)[0] == "E330"


def test_locale_tables_reference_existing_dataset_aliases(store):
    loc = load_locale("he")
    missing = sorted(v for v in loc.terms.values() if store.resolve_alias(v) is None)
    assert missing == []
