import pytest

from ingredientguard.matcher import collapse_conjunctions, match_ingredient
from ingredientguard.parser import iter_leaves, iter_nodes, parse_ingredients


def leaf_names(text, store=None):
    items = parse_ingredients(text).items
    if store is not None:
        collapse_conjunctions(items, store)
    return [n.normalized for n, _ in iter_leaves(items)]


def test_salt_and_pepper_is_split_with_exact_spans():
    text = "Salt and pepper, sugar"
    result = parse_ingredients(text)
    pair = result.items[0]
    assert pair.role == "group" and pair.conjunction
    assert [c.normalized for c in pair.children] == ["salt", "pepper"]
    for node, _ in iter_nodes(result.items):
        assert text[node.start:node.end] == node.raw


@pytest.mark.parametrize("text, expected", [
    ("salt & pepper", ["salt", "pepper"]),
    ("palm and/or sunflower oil", ["palm", "sunflower oil"]),
    ("E330 and E331", ["e330", "e331"]),
    ("onion, garlic and paprika", ["onion", "garlic", "paprika"]),
    ("salt, pepper, and garlic", ["salt", "pepper", "garlic"]),
])
def test_conjunction_variants(text, expected):
    assert leaf_names(text) == expected


@pytest.mark.parametrize("text", [
    "mono- and diglycerides of fatty acids",
    "mono and diglycerides",
    "sweet and sour sauce",
    "salt and vinegar seasoning",
    "vitamins and minerals",
])
def test_protected_names_are_not_split(text):
    node = parse_ingredients(text).items[0]
    assert not node.conjunction and not node.children


def test_class_label_with_and_keeps_children():
    node = parse_ingredients("emulsifier and stabilizer (E471, guar gum)").items[0]
    assert node.role == "class" and not node.conjunction
    assert [c.normalized for c in node.children] == ["e471", "guar gum"]


def test_allergen_statement_with_and_is_not_an_ingredient():
    result = parse_ingredients("sugar, cocoa. May contain milk and nuts.")
    assert [n.normalized for n in result.items] == ["sugar", "cocoa"]
    assert result.statements == ["May contain milk and nuts"]


def test_percent_stays_with_the_pair():
    pair = parse_ingredients("salt and pepper 2%").items[0]
    assert pair.percent == 2.0
    assert [c.percent for c in pair.children] == [None, None]


def test_dataset_alias_collapses_proposed_split():
    from ingredientguard.store import DatasetStore

    store = DatasetStore.from_records([
        {"id": "x:pb", "name": "peanut and honey crunch", "nova": 3},
        {"id": "x:salt", "name": "salt", "nova": 2},
        {"id": "x:pepper", "name": "pepper", "nova": 1},
    ], [])
    items = parse_ingredients("peanut and honey crunch, salt and pepper").items
    assert items[0].conjunction and items[0].children  # parser only proposes
    notes = collapse_conjunctions(items, store)
    assert not items[0].children and items[0].role == "leaf"
    assert match_ingredient(items[0], store).entry.id == "x:pb"
    assert [c.normalized for c in items[1].children] == ["salt", "pepper"]
    assert len(notes) == 1


def test_shared_head_noun_via_parent_context(store):
    items = parse_ingredients("palm and sunflower oil").items
    collapse_conjunctions(items, store)
    matches = [match_ingredient(n, store, parent=p).entry.id for n, p in iter_leaves(items)]
    assert matches == ["ig:palm-oil", "ig:sunflower-oil"]


def test_report_rows_expose_conjunction(analyze):
    report = analyze("salt and pepper, oats")
    pair = report["ingredients"][0]
    assert pair["conjunction"] is True and pair["status"] == "GROUP"
    assert report["summary"]["total"] == 3 and report["summary"]["unmatched"] == 0
