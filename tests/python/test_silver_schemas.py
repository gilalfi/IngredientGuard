"""Silver schema sanity: builders are registered and raise an actionable
error when Pandera is not installed. Full DataFrame validation happens
only in the scheduled data-pipeline workflow (pandera is a dev-pipeline
dep, not a runtime one)."""
from __future__ import annotations

import importlib

import pytest

from ingredientguard.pipelines import silver_schemas as mod


def test_available_lists_all_three_tiers():
    assert set(mod.available()) == {"off_ingredients", "usda_foods", "merged"}


def test_unknown_schema_name_raises_with_helpful_message():
    with pytest.raises(KeyError) as exc_info:
        mod.schema("bogus")
    assert "off_ingredients" in str(exc_info.value)


def test_schema_builder_raises_without_pandera(monkeypatch):
    """When pandera isn't installed, calling a builder should raise
    ImportError with the documented hint — not a cryptic AttributeError."""
    import sys

    # Hide `pandera.pandas` even if it happens to be importable in dev envs.
    monkeypatch.setitem(sys.modules, "pandera.pandas", None)
    importlib.reload(mod)
    try:
        with pytest.raises(ImportError) as exc_info:
            mod.schema("off_ingredients")
        assert "pandera" in str(exc_info.value).lower()
    finally:
        monkeypatch.undo()
        importlib.reload(mod)


def test_schema_builders_run_when_pandera_is_available():
    pa = pytest.importorskip("pandera.pandas")
    for name in mod.available():
        s = mod.schema(name)
        assert isinstance(s, pa.DataFrameSchema)
        # Every schema is strict + coerces types.
        assert s.strict is True
        assert s.coerce is True
