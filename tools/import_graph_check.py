"""Fail when `pipeline/` imports anything under `web.`.

ADR-0001 commits the engine to one-way dependency: the public web/PWA
layer is a *consumer* of `pipeline/`, never the other way around. This
check is wired into CI (and can be run locally) so a stray import can't
quietly turn into a cycle.

Usage:
    python tools/import_graph_check.py                 # scan pipeline/
    python tools/import_graph_check.py --root X        # scan X instead
    python tools/import_graph_check.py --forbid Y --root X  # scan X, forbid Y.*

Exits 0 on success, 1 on the first violation set, 2 on bad arguments.
"""
from __future__ import annotations

import argparse
import ast
import sys
from pathlib import Path
from typing import Iterable


Violation = tuple[Path, int, str]


def _forbidden(name: str, forbid: str) -> bool:
    return name == forbid or name.startswith(f"{forbid}.")


def scan_file(path: Path, forbid: str) -> list[Violation]:
    """Return every forbidden import in `path`, as (path, lineno, module) rows."""
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    try:
        tree = ast.parse(source, filename=str(path))
    except SyntaxError:
        # Syntax errors are someone else's problem; don't double-report.
        return []
    hits: list[Violation] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if _forbidden(alias.name, forbid):
                    hits.append((path, node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            # Only guard absolute imports: relative (level>0) imports stay
            # inside their own package and cannot reach `web.` anyway.
            if node.level == 0 and node.module and _forbidden(node.module, forbid):
                hits.append((path, node.lineno, node.module))
    return hits


def scan_tree(root: Path, forbid: str) -> list[Violation]:
    violations: list[Violation] = []
    for py in sorted(root.rglob("*.py")):
        if "__pycache__" in py.parts:
            continue
        violations.extend(scan_file(py, forbid))
    return violations


def format_violations(violations: Iterable[Violation], forbid: str) -> str:
    rows = list(violations)
    if not rows:
        return ""
    lines = [f"pipeline must not import {forbid!r}:"]
    for path, line, mod in rows:
        lines.append(f"  {path}:{line}: imports {mod!r}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Guard pipeline/ against web/ imports.")
    parser.add_argument("--root", default="pipeline", help="Directory to scan (default: pipeline)")
    parser.add_argument("--forbid", default="web", help="Top-level package name to forbid (default: web)")
    args = parser.parse_args(argv)

    root = Path(args.root)
    if not root.is_dir():
        sys.stderr.write(f"import_graph_check: root not found: {root}\n")
        return 2

    violations = scan_tree(root, args.forbid)
    if violations:
        sys.stderr.write(format_violations(violations, args.forbid) + "\n")
        return 1
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
