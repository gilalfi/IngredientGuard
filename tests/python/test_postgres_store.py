"""PostgresStore unit tests: SQL shape + offline fallbacks.

We don't require a running Postgres: `load()` is skipped and `batch_exact`
/ `fuzzy_candidates` exercise the in-memory fallback. SQL statement
tests pin the batched-ANY + pg_trgm shape so a future refactor can't
silently break the Gold-tier contract.
"""
from __future__ import annotations

import pytest

from ingredientguard.errors import DatasetError
from ingredientguard.postgres_store import PostgresStore
from ingredientguard.store import Entry


def _store_with_sample() -> PostgresStore:
    entries = {
        "ig:sugar": Entry(type="ingredient", id="ig:sugar", name="sugar",
                          category="sweetener", nova=2, flags=("added_sugar",),
                          synonyms=("saccharose",), source="curated"),
        "ig:palm-oil": Entry(type="ingredient", id="ig:palm-oil", name="palm oil",
                             category="fat_oil", nova=2, flags=("palm_oil",),
                             synonyms=(), source="curated"),
        "E330": Entry(type="additive", id="E330", name="citric acid",
                      category="acidifier", nova=3, flags=(), synonyms=(),
                      risk="low", function="acidifier", source="curated"),
    }
    aliases = {
        "sugar": ("ig:sugar", True),
        "saccharose": ("ig:sugar", False),
        "palm oil": ("ig:palm-oil", True),
        "citric acid": ("E330", True),
    }
    return PostgresStore(dsn="postgresql://fake", entries=entries, aliases=aliases)


# ---------- SQL shape ----------


def test_batch_exact_sql_uses_array_parameter():
    stmt = PostgresStore.batch_exact_sql()
    assert "WHERE alias = ANY(%s)" in stmt
    assert "FROM ingredient_alias" in stmt


def test_fuzzy_candidates_sql_uses_pg_trgm_operators():
    stmt = PostgresStore.fuzzy_candidates_sql(threshold=0.3, limit=5)
    # `%` is the trigram-similarity operator (escaped as `%%` for psycopg).
    assert "WHERE alias %% %s" in stmt
    assert "alias <-> %s" in stmt
    assert "LIMIT 5" in stmt
    assert ">= 0.3" in stmt


def test_fuzzy_candidates_sql_respects_configurable_limit_and_threshold():
    stmt = PostgresStore.fuzzy_candidates_sql(threshold=0.45, limit=12)
    assert "LIMIT 12" in stmt
    assert ">= 0.45" in stmt


@pytest.mark.parametrize("bad", [0.0, 1.0, -0.1, 2.0])
def test_fuzzy_candidates_sql_rejects_bad_threshold(bad):
    with pytest.raises(ValueError):
        PostgresStore.fuzzy_candidates_sql(threshold=bad)


def test_fuzzy_candidates_sql_rejects_zero_limit():
    with pytest.raises(ValueError):
        PostgresStore.fuzzy_candidates_sql(limit=0)


# ---------- public surface mirrors DatasetStore ----------


def test_exposes_same_derived_attrs_as_datasetstore():
    store = _store_with_sample()
    assert isinstance(store.fuzzy_names, list) and len(store.fuzzy_names) == 4
    assert store.fuzzy_names == sorted(store.aliases)
    # `sorted_token_index` keys are tokens sorted alphabetically — same
    # shape DatasetStore builds; matcher.py relies on this.
    assert "acid citric" in store.sorted_token_index
    assert store.sorted_token_index["acid citric"] == ["citric acid"]
    assert store.fingerprint  # non-empty
    assert store.version.startswith("postgres+")


def test_resolve_alias_returns_entry_and_primary_flag():
    store = _store_with_sample()
    hit = store.resolve_alias("sugar")
    assert hit is not None
    entry, is_primary = hit
    assert entry.id == "ig:sugar"
    assert is_primary is True
    hit2 = store.resolve_alias("saccharose")
    assert hit2 is not None and hit2[1] is False
    assert store.resolve_alias("nonexistent") is None


def test_counts_matches_the_sample_entries():
    store = _store_with_sample()
    assert store.counts() == {"ingredients": 2, "additives": 1, "aliases": 4}


def test_get_additive_returns_only_additives():
    store = _store_with_sample()
    assert store.get_additive("E330") is not None
    assert store.get_additive("ig:sugar") is None  # not an additive
    assert store.get_additive("missing") is None


# ---------- offline fallbacks ----------


def test_batch_exact_offline_uses_in_memory_dict():
    store = _store_with_sample()
    # `_conn_factory` is None (offline), so `batch_exact` reads `aliases`.
    result = store.batch_exact(["sugar", "nonexistent", "palm oil", "sugar"])
    assert result == {
        "sugar": ("ig:sugar", True),
        "palm oil": ("ig:palm-oil", True),
    }


def test_batch_exact_handles_empty_input():
    store = _store_with_sample()
    assert store.batch_exact([]) == {}


def test_fuzzy_candidates_offline_uses_difflib_fallback():
    store = _store_with_sample()
    hits = store.fuzzy_candidates("sguar", threshold=0.5, limit=3)
    # "sugar" should surface as the top candidate on an SGuar typo.
    assert hits, "expected at least one candidate on an obvious typo"
    assert hits[0][0] == "sugar"
    assert hits[0][1] == "ig:sugar"
    assert 0.5 <= hits[0][2] <= 1.0


def test_fuzzy_candidates_empty_needle_returns_empty():
    store = _store_with_sample()
    assert store.fuzzy_candidates("") == []


# ---------- load() surfaces an actionable error without psycopg ----------


def test_load_without_psycopg_raises_dataseterror(monkeypatch):
    """Simulate a system without psycopg; load() must raise DatasetError
    with a hint rather than a bare ImportError."""
    import sys

    monkeypatch.setitem(sys.modules, "psycopg", None)
    with pytest.raises(DatasetError) as exc_info:
        PostgresStore.load("postgresql://fake/ingredientguard")
    assert "psycopg" in str(exc_info.value).lower()
    assert exc_info.value.hint is not None
