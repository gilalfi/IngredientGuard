"""`bi_snapshot.py --public-catalog` tags the manifest without changing
redaction. Strict defaults (raw_text dropped, occurrences >= 5 on
unmatched hotlist) still apply."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from ingredientguard.telemetry.store import open_store
from ingredientguard.telemetry.writer import SqlWriter

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "bi_snapshot.py"


@pytest.fixture(scope="module")
def snap():
    spec = importlib.util.spec_from_file_location("bi_snapshot", TOOL)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _seed(store_path: Path) -> None:
    con = open_store(store_path)
    try:
        SqlWriter(con)([
            {
                "type": "session_start",
                "session_id": "01PUBLIC",
                "occurred_at": "2026-12-28T00:00:00Z",
                "extension_version": "0.1.0",
                "engine_version": "0.1.0",
                "platform": "linux",
            },
        ])
    finally:
        con.close()


def test_default_manifest_is_user_telemetry(snap, tmp_path):
    store = tmp_path / "t.sqlite"
    out = tmp_path / "snap"
    _seed(store)
    exit_code = snap.main(["--store", str(store), "--out", str(out)])
    assert exit_code == 0
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["kind"] == "user-telemetry"
    assert manifest["k_anonymity_floor"] == 5


def test_public_catalog_flag_sets_kind_without_touching_redaction(snap, tmp_path):
    store = tmp_path / "t.sqlite"
    out = tmp_path / "snap"
    _seed(store)
    exit_code = snap.main(["--store", str(store), "--out", str(out), "--public-catalog"])
    assert exit_code == 0
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["kind"] == "public-catalog"
    # Redaction policy is unchanged.
    assert manifest["k_anonymity_floor"] == 5
    assert "raw_text" in manifest["redacted_columns"]
    assert "normalized_text" in manifest["redacted_columns"]
    assert "sample_raw_text" in manifest["redacted_columns"]
