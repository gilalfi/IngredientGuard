import json

import pytest

from ingredientguard.analyze import AnalysisOptions, analyze_text
from ingredientguard.errors import DatasetError
from ingredientguard.store import DatasetStore, merge_stores

from conftest import FIXTURES, SAMPLES


def test_sample_dataset_loads_cleanly(store):
    counts = store.counts()
    assert counts["ingredients"] > 100 and counts["additives"] > 50
    assert store.warnings == []
    assert store.collisions == []


def test_missing_dataset_has_actionable_error(tmp_path):
    with pytest.raises(DatasetError) as exc:
        DatasetStore.load(tmp_path / "nope")
    assert exc.value.hint


def test_empty_directory_is_rejected(tmp_path):
    with pytest.raises(DatasetError):
        DatasetStore.load(tmp_path)


def test_malformed_json_reports_line(tmp_path):
    bad = tmp_path / "ingredients.json"
    bad.write_text('{"ingredients": [ {"name": "sugar", }', encoding="utf-8")
    with pytest.raises(DatasetError) as exc:
        DatasetStore.load(tmp_path)
    assert "line" in exc.value.message


def test_invalid_records_skipped_with_warnings():
    store = DatasetStore.load(FIXTURES / "partially_invalid_dataset.json")
    assert set(store.entries) == {"ig:ok", "E330"}
    assert len(store.warnings) == 3


def test_sqlite_roundtrip_is_equivalent(tmp_path, store):
    db = store.write_sqlite(tmp_path / "ig.sqlite")
    loaded = DatasetStore.load(db)
    assert loaded.fingerprint == store.fingerprint
    text = "Sugar, palm oil, hazelnuts 13%, emulsifier: lecithins (soya), vanillin"
    a = analyze_text(text, store, AnalysisOptions())
    b = analyze_text(text, loaded, AnalysisOptions())
    assert a["score"] == b["score"] and a["ingredients"] == b["ingredients"]


def test_json_export_roundtrip(tmp_path, store):
    out = tmp_path / "export.json"
    out.write_text(json.dumps(store.to_json_dict()), encoding="utf-8")
    assert DatasetStore.load(out).fingerprint == store.fingerprint


def test_corrupt_sqlite_is_a_dataset_error(tmp_path):
    bad = tmp_path / "bad.sqlite"
    bad.write_bytes(b"not a database")
    with pytest.raises(DatasetError):
        DatasetStore.load(bad)


def test_merge_prefers_earlier_sources(store):
    override = DatasetStore.from_records(
        [{"id": "ig:sugar", "name": "sugar", "nova": 4, "category": "x"}], [], {"version": "override"}
    )
    merged = merge_stores([override, store])
    assert merged.entries["ig:sugar"].nova == 4
    assert len(merged.entries) == len(store.entries)


def test_alias_collisions_are_reported():
    s = DatasetStore.from_records(
        [{"id": "a", "name": "thing", "nova": 1}, {"id": "b", "name": "other", "synonyms": ["thing"], "nova": 2}], []
    )
    assert s.resolve_alias("thing")[0].id == "a"
    assert s.collisions
