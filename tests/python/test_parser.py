import pytest

from ingredientguard.errors import InputError
from ingredientguard.parser import iter_leaves, iter_nodes, parse_ingredients


def leaves(text):
    return [n for n, _ in iter_leaves(parse_ingredients(text).items)]


def test_simple_list_and_label_prefix():
    result = parse_ingredients("Ingredients: Sugar, Salt; Water.")
    assert [n.normalized for n in result.items] == ["sugar", "salt", "water"]
    assert not result.warnings


def test_spans_point_back_to_raw_text():
    text = "Ingredients: Whole wheat flour (62%), emulsifiers (soy lecithin, E471), salt."
    result = parse_ingredients(text)
    for node, _ in iter_nodes(result.items):
        assert text[node.start:node.end] == node.raw


def test_percentages_inside_and_outside_brackets():
    items = parse_ingredients("oats (48%), honey 9%, hazelnuts (min. 13%)").items
    assert [i.percent for i in items] == [48.0, 9.0, 13.0]
    assert all(not i.children for i in items)


def test_class_label_with_children():
    item = parse_ingredients("emulsifiers (soy lecithin, E471)").items[0]
    assert item.role == "class"
    assert [c.normalized for c in item.children] == ["soy lecithin", "e471"]
    assert item.children[1].e_number == "E471"


def test_class_label_with_single_e_number():
    item = parse_ingredients("colour (E150d)").items[0]
    assert item.role == "class"
    assert item.children[0].e_number == "E150d"


def test_colon_class_syntax():
    item = parse_ingredients("raising agent: sodium bicarbonate").items[0]
    assert item.role == "class"
    assert item.children[0].normalized == "sodium bicarbonate"


def test_ingredient_with_e_number_in_brackets_keeps_name():
    item = parse_ingredients("lecithin (E322)").items[0]
    assert item.role == "leaf"
    assert item.normalized == "lecithin"
    assert item.e_number == "E322"


def test_single_item_brackets_become_detail():
    item = parse_ingredients("vegetable oil (palm)").items[0]
    assert item.role == "leaf"
    assert item.detail == "palm"
    assert parse_ingredients("whey (from milk)").items[0].detail == "milk"


def test_nested_compound_ingredients():
    text = "granola (oats, crisp rice (rice flour, sugar, salt)), honey"
    result = parse_ingredients(text)
    granola = result.items[0]
    assert granola.role == "group"
    crisp = granola.children[1]
    assert [c.normalized for c in crisp.children] == ["rice flour", "sugar", "salt"]
    assert crisp.children[0].path == "0.1.0"
    assert [n.normalized for n in leaves(text)] == ["oats", "rice flour", "sugar", "salt", "honey"]


def test_including_brackets_create_children():
    item = parse_ingredients("natural flavourings (including caffeine)").items[0]
    assert [c.normalized for c in item.children] == ["caffeine"]


def test_allergen_statements_are_separated():
    result = parse_ingredients("sugar, cocoa butter. May contain traces of nuts, milk. Contains: soy")
    assert [n.normalized for n in result.items] == ["sugar", "cocoa butter"]
    assert result.statements == ["May contain traces of nuts, milk", "Contains: soy"]


def test_contains_less_than_prefix_is_not_a_statement():
    result = parse_ingredients("water, contains 2% or less of: salt, vinegar")
    assert [n.normalized for n in result.items] == ["water", "salt", "vinegar"]
    assert result.statements == []


def test_european_decimal_comma_and_abbreviation_dots():
    result = parse_ingredients("cocoa 8,5%, cultures (S. thermophilus, L. bulgaricus)")
    assert result.items[0].percent == 8.5
    assert [c.normalized for c in result.items[1].children] == ["s thermophilus", "l bulgaricus"]


def test_unbalanced_brackets_warn_but_parse():
    result = parse_ingredients("sugar, chocolate (cocoa, sugar, salt")
    assert result.warnings
    assert [c.normalized for c in result.items[1].children] == ["cocoa", "sugar", "salt"]
    stray = parse_ingredients("sugar), salt")
    assert stray.warnings and [n.normalized for n in stray.items] == ["sugar", "salt"]


def test_empty_and_whitespace_input():
    assert parse_ingredients("").items == []
    assert parse_ingredients("   ,  ; ").items == []


def test_non_string_and_oversized_input():
    with pytest.raises(InputError):
        parse_ingredients(None)
    with pytest.raises(InputError):
        parse_ingredients("a, " * 10_000)
