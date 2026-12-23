from ingredientguard.matcher import FUZZY, MATCHED, UNMATCHED, match_ingredient, similarity
from ingredientguard.parser import iter_leaves, parse_ingredients


def match_all(text, store, threshold=0.86):
    return [(n, match_ingredient(n, store, threshold, p)) for n, p in iter_leaves(parse_ingredients(text).items)]


def match_one(text, store, threshold=0.86):
    return match_all(text, store, threshold)[0][1]


def test_exact_and_synonym(store):
    m = match_one("sugar", store)
    assert (m.status, m.method, m.entry.id) == (MATCHED, "exact", "ig:sugar")
    m = match_one("Cane Sugar", store)
    assert (m.status, m.method, m.entry.id) == (MATCHED, "synonym", "ig:sugar")


def test_e_numbers_and_family_fallback(store):
    m = match_one("E330", store)
    assert (m.method, m.entry.name) == ("e_number", "citric acid")
    m = match_one("INS 471", store)
    assert m.entry.id == "E471"
    m = match_one("E150b", store)  # sub-code not in dataset -> family E150
    assert (m.method, m.entry.id) == ("e_number_family", "E150")


def test_additive_by_name(store):
    m = match_one("sodium bicarbonate", store)
    assert m.entry.type == "additive" and m.entry.id == "E500"


def test_detail_and_parent_combination(store):
    m = match_one("vegetable oil (palm)", store)
    assert (m.method, m.entry.id) == ("detail_combined", "ig:palm-oil")
    results = match_all("vegetable oils (sunflower, rapeseed)", store)
    assert [r.entry.id for _, r in results] == ["ig:sunflower-oil", "ig:rapeseed-oil"]
    assert all(r.method == "parent_combined" for _, r in results)


def test_qualifier_stripping_and_singular(store):
    m = match_one("organic coconut sugar", store)
    assert (m.method, m.entry.id) == ("qualifier_stripped", "ig:coconut-sugar")
    m = match_one("BHT for freshness", store)
    assert m.entry.id == "E321"
    m = match_one("roasted almond", store)
    assert m.entry.id == "ig:almonds"


def test_fuzzy_typo_matches_with_confidence(store):
    m = match_one("sunflowr oil", store)
    assert m.status == FUZZY
    assert m.entry.id == "ig:sunflower-oil"
    assert 0.86 <= m.confidence < 1.0


def test_unmatched_is_never_fabricated(store):
    m = match_one("zorblax crystal extract", store)
    assert m.status == UNMATCHED
    assert m.entry is None and m.method is None and m.confidence == 0.0


def test_unmatched_keeps_candidates_for_review(store):
    m = match_one("sorbitol", store)
    assert m.status == UNMATCHED
    assert all(c["score"] < 0.86 for c in m.candidates)


def test_threshold_controls_fuzzy_acceptance(store):
    assert match_one("sunflowr oil", store, threshold=0.99).status == UNMATCHED
    assert match_one("sunflowr oil", store, threshold=0.86).status == FUZZY


def test_short_strings_are_not_fuzzed(store):
    assert match_one("xyz", store).status == UNMATCHED


def test_similarity_is_symmetric_and_order_tolerant():
    assert similarity("wheat flour", "flour wheat") == 1.0
    assert similarity("abc", "xyz") == 0.0
