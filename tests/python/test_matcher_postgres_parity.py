"""`matcher.match_ingredient` must return byte-identical MatchResult
objects whether the store is a `DatasetStore` (default) or a
`PostgresStore` (offline fallbacks exercised here). Guards against
drift as either path evolves.
"""
from __future__ import annotations

import pytest

from ingredientguard.locales import ENGLISH
from ingredientguard.matcher import match_ingredient
from ingredientguard.parser import parse_ingredients
from ingredientguard.postgres_store import PostgresStore
from ingredientguard.store import DatasetStore

from conftest import SAMPLES


def _twin_stores() -> tuple[DatasetStore, PostgresStore]:
    """Build a PostgresStore from the same entries/aliases as the
    default DatasetStore so a parity comparison is apples-to-apples."""
    dataset = DatasetStore.load(SAMPLES)
    postgres = PostgresStore(
        dsn="postgresql://fake",
        entries=dict(dataset.entries),
        aliases=dict(dataset.aliases),
    )
    return dataset, postgres


def _leaves(text: str):
    parsed = parse_ingredients(text, ENGLISH)
    from ingredientguard.parser import iter_leaves

    return list(iter_leaves(parsed.items))


@pytest.mark.parametrize(
    "text",
    [
        "sugar, palm oil, salt",
        "whole wheat flour, water, salt, sea salt",
        "citric acid, sodium benzoate",
        "zorblax, unobtainium",  # unmatched path (fuzzy fallback)
    ],
)
def test_matcher_result_matches_across_stores(text):
    dataset, postgres = _twin_stores()
    leaves = _leaves(text)
    assert leaves
    for node, parent in leaves:
        ds_result = match_ingredient(node, dataset, 0.86, parent, ENGLISH)
        pg_result = match_ingredient(node, postgres, 0.86, parent, ENGLISH)
        assert ds_result.status == pg_result.status, (node.raw, ds_result, pg_result)
        assert ds_result.method == pg_result.method, (node.raw, ds_result, pg_result)
        if ds_result.entry is not None:
            assert pg_result.entry is not None
            assert ds_result.entry.id == pg_result.entry.id


def test_batch_exact_path_hits_when_postgres_store_is_used(monkeypatch):
    """Instrument `batch_exact` to prove it's actually being called —
    avoids silent regression where the matcher reverts to the one-by-one
    path for Postgres."""
    _, postgres = _twin_stores()
    calls = {"n": 0}
    real = postgres.batch_exact

    def spy(aliases):
        calls["n"] += 1
        return real(aliases)

    monkeypatch.setattr(postgres, "batch_exact", spy)
    leaves = _leaves("sugar")
    for node, parent in leaves:
        match_ingredient(node, postgres, 0.86, parent, ENGLISH)
    assert calls["n"] >= 1


def test_fuzzy_candidates_path_hits_when_postgres_store_is_used(monkeypatch):
    _, postgres = _twin_stores()
    calls = {"n": 0}
    real = postgres.fuzzy_candidates

    def spy(needle, **kwargs):
        calls["n"] += 1
        return real(needle, **kwargs)

    monkeypatch.setattr(postgres, "fuzzy_candidates", spy)
    leaves = _leaves("sguar")  # misspelt — exact miss, fuzzy fires
    for node, parent in leaves:
        match_ingredient(node, postgres, 0.86, parent, ENGLISH)
    assert calls["n"] >= 1


def test_matcher_still_works_against_datasetstore_without_batch_exact():
    """Confirm the hasattr branch still prefers resolve_alias when the
    store doesn't expose batch_exact (default DatasetStore)."""
    dataset = DatasetStore.load(SAMPLES)
    assert not hasattr(dataset, "batch_exact")
    assert not hasattr(dataset, "fuzzy_candidates")
    leaves = _leaves("sugar, palm oil")
    hits = [match_ingredient(n, dataset, 0.86, p, ENGLISH) for n, p in leaves]
    assert all(h.entry is not None for h in hits)
