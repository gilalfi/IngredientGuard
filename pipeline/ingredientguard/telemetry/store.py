"""Telemetry store: open a SQLite connection with the right PRAGMAs
and apply pending migrations idempotently.

Design notes
------------
* `journal_mode = WAL` is persistent on the database file, but we reassert it
  on every open so a fresh file starts in WAL immediately.
* `synchronous` and `foreign_keys` are *per-connection* PRAGMAs — SQLite
  resets them for each new connection, so `open_store()` is the only
  supported way to get a connection. Do not create raw `sqlite3.connect()`
  handles against the telemetry file.
* The `meta` table is bootstrapped by this module before any migration runs,
  so migration files only own fact/dim tables. This keeps a brand new file
  and a once-migrated file on the same code path.
* Migrations run inside an explicit `BEGIN ... COMMIT` so a half-applied
  migration cannot leave the schema in an inconsistent state.
"""
from __future__ import annotations

import sqlite3
from pathlib import Path

from .schema import SCHEMA_VERSION, migrations


def open_store(path: Path | str) -> sqlite3.Connection:
    """Return a configured, migrated connection to the telemetry store.

    Creates the file (and parent directories) if needed. Safe to call
    repeatedly — re-opening an existing store does not re-run migrations
    and preserves all rows.
    """
    resolved = Path(path)
    resolved.parent.mkdir(parents=True, exist_ok=True)
    # The sidecar's Collector drains events on a daemon thread, so the
    # writer uses this connection from a non-owning thread. All access is
    # serialised through the Collector's single flusher — we never share
    # the connection across threads concurrently.
    con = sqlite3.connect(str(resolved), check_same_thread=False)
    con.row_factory = sqlite3.Row
    _apply_pragmas(con)
    _bootstrap_meta(con)
    _run_migrations(con)
    return con


def _apply_pragmas(con: sqlite3.Connection) -> None:
    con.execute("PRAGMA journal_mode = WAL")
    con.execute("PRAGMA synchronous = NORMAL")
    con.execute("PRAGMA foreign_keys = ON")


def _bootstrap_meta(con: sqlite3.Connection) -> None:
    con.execute(
        "CREATE TABLE IF NOT EXISTS meta ("
        "  key   TEXT PRIMARY KEY,"
        "  value TEXT NOT NULL"
        ")"
    )
    con.commit()


def _current_version(con: sqlite3.Connection) -> int:
    row = con.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
    return int(row["value"]) if row else 0


def _run_migrations(con: sqlite3.Connection) -> None:
    current = _current_version(con)
    for version, _name, sql in migrations():
        if version <= current:
            continue
        con.executescript(f"BEGIN;\n{sql}\nCOMMIT;")
        con.execute(
            "INSERT INTO meta (key, value) VALUES ('schema_version', ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (str(version),),
        )
        con.commit()
    final = _current_version(con)
    if final != SCHEMA_VERSION:
        raise RuntimeError(
            f"telemetry schema: expected version {SCHEMA_VERSION}, found {final}"
        )
