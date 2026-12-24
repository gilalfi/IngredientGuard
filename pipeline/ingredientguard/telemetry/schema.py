"""Telemetry schema: version constant and migration file loader.

Migration files live in `migrations/` and are named `NNN_name.sql` where NNN is
the schema version the file migrates *to*. They are applied in lexicographic
order and never edited after release — add a new file to change the schema.
"""
from __future__ import annotations

from pathlib import Path

SCHEMA_VERSION = 1

_MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"


def migrations() -> list[tuple[int, str, str]]:
    """Return `[(version, filename, sql), ...]` in ascending version order."""
    out: list[tuple[int, str, str]] = []
    for path in sorted(_MIGRATIONS_DIR.glob("*.sql")):
        stem = path.stem
        version_str, _, _ = stem.partition("_")
        try:
            version = int(version_str)
        except ValueError as exc:
            raise RuntimeError(f"telemetry migration filename must start with a version: {path.name}") from exc
        out.append((version, path.name, path.read_text(encoding="utf-8")))
    return out
