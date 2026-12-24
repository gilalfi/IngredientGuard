"""Import-graph guard: scan a tree, catch forbidden imports."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

TOOL_PATH = Path(__file__).resolve().parents[2] / "tools" / "import_graph_check.py"


@pytest.fixture(scope="module")
def igc():
    spec = importlib.util.spec_from_file_location("import_graph_check", TOOL_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["import_graph_check"] = module
    spec.loader.exec_module(module)
    return module


# ---------- unit: scan_file ----------


def test_clean_file_has_no_violations(tmp_path, igc):
    f = tmp_path / "clean.py"
    f.write_text("import os\nfrom typing import Optional\n", encoding="utf-8")
    assert igc.scan_file(f, "web") == []


def test_absolute_web_import_flagged(tmp_path, igc):
    f = tmp_path / "bad.py"
    f.write_text("import web\n", encoding="utf-8")
    hits = igc.scan_file(f, "web")
    assert len(hits) == 1
    _path, lineno, mod = hits[0]
    assert (lineno, mod) == (1, "web")


def test_submodule_import_flagged(tmp_path, igc):
    f = tmp_path / "bad.py"
    f.write_text("from web.api import main\n", encoding="utf-8")
    hits = igc.scan_file(f, "web")
    assert [(h[1], h[2]) for h in hits] == [(1, "web.api")]


def test_similarly_named_package_not_flagged(tmp_path, igc):
    """`webkit`, `webbrowser` share the prefix but are not `web`."""
    f = tmp_path / "ok.py"
    f.write_text("import webbrowser\nfrom webkit import foo\n", encoding="utf-8")
    assert igc.scan_file(f, "web") == []


def test_relative_imports_are_ignored(tmp_path, igc):
    """A relative `from . import web` stays inside its own package."""
    f = tmp_path / "ok.py"
    f.write_text("from . import web\nfrom .web import bar\n", encoding="utf-8")
    assert igc.scan_file(f, "web") == []


def test_syntax_error_does_not_crash_the_scan(tmp_path, igc):
    f = tmp_path / "broken.py"
    f.write_text("def f( :\n", encoding="utf-8")
    assert igc.scan_file(f, "web") == []


# ---------- integration: scan_tree + main ----------


def test_scan_tree_walks_recursively(tmp_path, igc):
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "a.py").write_text("import os\n", encoding="utf-8")
    (tmp_path / "pkg" / "b.py").write_text("from web.api.app import main\n", encoding="utf-8")
    (tmp_path / "pkg" / "__pycache__").mkdir()
    (tmp_path / "pkg" / "__pycache__" / "x.py").write_text("import web\n", encoding="utf-8")
    hits = igc.scan_tree(tmp_path, "web")
    # The __pycache__ file is ignored; only b.py is flagged.
    assert len(hits) == 1
    assert hits[0][2] == "web.api.app"


def test_main_exit_code_0_on_clean_tree(tmp_path, igc, capsys):
    (tmp_path / "ok.py").write_text("import os\n", encoding="utf-8")
    code = igc.main(["--root", str(tmp_path)])
    assert code == 0
    assert capsys.readouterr().err == ""


def test_main_exit_code_1_on_violation(tmp_path, igc, capsys):
    (tmp_path / "bad.py").write_text("import web\n", encoding="utf-8")
    code = igc.main(["--root", str(tmp_path)])
    assert code == 1
    err = capsys.readouterr().err
    assert "pipeline must not import 'web'" in err
    assert "bad.py:1" in err


def test_main_exit_code_2_on_missing_root(tmp_path, igc, capsys):
    code = igc.main(["--root", str(tmp_path / "nope")])
    assert code == 2


# ---------- the real repo is clean ----------


def test_repo_pipeline_does_not_import_web(igc):
    """Regression guard: run the real check against the real pipeline tree."""
    repo_pipeline = Path(__file__).resolve().parents[2] / "pipeline"
    violations = igc.scan_tree(repo_pipeline, "web")
    assert violations == [], igc.format_violations(violations, "web")
