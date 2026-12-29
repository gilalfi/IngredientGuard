"""PostgreSQL-backed dataset store with pg_trgm fuzzy index.

An optional, advanced deployment path alongside the default `DatasetStore`
(directory / JSON / SQLite). Keeps the public surface — `entries`,
`aliases`, `fuzzy_names`, `resolve_alias`, `get_additive`, `counts()`,
`fingerprint`, `version` — identical so the existing matcher works
unchanged.

The win over SQLite at 100k+ aliases:
  * **batched exact lookup** via ``WHERE alias = ANY(%s)`` — one
    round-trip for N aliases instead of N round-trips or a full scan;
  * **pg_trgm GIN fuzzy fallback** via the ``%`` similarity operator
    and the ``<->`` distance operator — the index does the filtering
    instead of Python iterating every alias.

``psycopg`` (v3) is imported lazily. Clients that stick to the default
store never need it. When not installed, `PostgresStore.load()` raises
`DatasetError` with an actionable hint.

Expected schema (Gold tier — see ``dbt/models/marts``)::

    CREATE EXTENSION IF NOT EXISTS pg_trgm;

    CREATE TABLE dim_ingredient (
      entry_id        TEXT PRIMARY KEY,
      type            TEXT NOT NULL,   -- 'ingredient' | 'additive'
      name            TEXT NOT NULL,
      category        TEXT,
      nova            INTEGER,
      flags           JSONB NOT NULL,
      synonyms        JSONB NOT NULL,
      risk            TEXT,
      function        TEXT,
      source          TEXT NOT NULL
    );

    CREATE TABLE ingredient_alias (
      alias           TEXT PRIMARY KEY,
      entry_id        TEXT NOT NULL REFERENCES dim_ingredient(entry_id),
      is_primary      BOOLEAN NOT NULL
    );
    CREATE INDEX ingredient_alias_trgm_idx
      ON ingredient_alias USING GIN (alias gin_trgm_ops);

    CREATE TABLE dataset_meta (
      key             TEXT PRIMARY KEY,
      value           TEXT NOT NULL
    );
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Iterable

from .errors import DatasetError
from .store import Entry

# Import psycopg lazily inside `load` + `connect` so the module import
# itself remains dep-free.
_PSYCOPG_IMPORT_HINT = (
    "Install `psycopg[binary]` (>=3) to use the Postgres backend, or keep "
    "the default dataset path (directory / JSON / SQLite)."
)


@dataclass
class PostgresStore:
    """DatasetStore-compatible facade over a Postgres `dim_ingredient` /
    `ingredient_alias` schema.

    Loads all entries + aliases into memory on construction so the
    existing matcher can read it like any other store. The `batch_exact`
    and `fuzzy_candidates` methods are the SQL hot-path that avoids the
    in-memory scan when a caller opts in.
    """

    dsn: str
    entries: dict[str, Entry] = field(default_factory=dict)
    aliases: dict[str, tuple[str, bool]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    collisions: list[str] = field(default_factory=list)
    meta: dict = field(default_factory=dict)

    # Public attrs mirroring DatasetStore. Set in `__post_init__`.
    fuzzy_names: list[str] = field(default_factory=list)
    sorted_token_index: dict[str, list[str]] = field(default_factory=dict)
    sorted_token_keys: list[str] = field(default_factory=list)
    fingerprint: str = ""
    version: str = "unversioned"

    _conn_factory: Any = None  # lazily bound in load()

    def __post_init__(self) -> None:
        # Mirror DatasetStore's derived state so matcher.py works unchanged.
        self.fuzzy_names = sorted(self.aliases)
        self.sorted_token_index = {}
        for alias in self.fuzzy_names:
            key = " ".join(sorted(alias.split()))
            self.sorted_token_index.setdefault(key, []).append(alias)
        self.sorted_token_keys = sorted(self.sorted_token_index)
        if not self.fingerprint:
            self.fingerprint = _fingerprint(self.entries)
        self.version = f"{self.meta.get('version', 'postgres')}+{self.fingerprint[:12]}"

    # ---------------------------------------------------------------- loading

    @classmethod
    def load(cls, dsn: str) -> "PostgresStore":
        """Materialise a PostgresStore by pulling every entry + alias in
        two batched SELECTs. Raises `DatasetError` on missing driver /
        schema / connection."""
        try:
            import psycopg  # type: ignore[import-not-found]
        except ImportError as exc:
            raise DatasetError(
                "Postgres backend requested but `psycopg` is not installed.",
                hint=_PSYCOPG_IMPORT_HINT,
            ) from exc

        try:
            with psycopg.connect(dsn) as conn:
                conn.read_only = True
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT entry_id, type, name, category, nova, flags,"
                        " synonyms, risk, function, source FROM dim_ingredient"
                    )
                    rows = cur.fetchall()
                    entries: dict[str, Entry] = {}
                    for entry_id, typ, name, category, nova, flags, synonyms, risk, function, source in rows:
                        entries[entry_id] = Entry(
                            type=typ,
                            id=entry_id,
                            name=name,
                            category=category or "",
                            nova=int(nova) if nova is not None else 0,
                            flags=tuple(_as_list(flags)),
                            synonyms=tuple(_as_list(synonyms)),
                            risk=risk,
                            function=function,
                            source=source or "postgres",
                        )
                    cur.execute(
                        "SELECT alias, entry_id, is_primary FROM ingredient_alias"
                    )
                    alias_rows = cur.fetchall()
                    cur.execute("SELECT key, value FROM dataset_meta")
                    meta = dict(cur.fetchall())
        except Exception as exc:  # psycopg.Error + general connection issues
            raise DatasetError(
                f"Could not load Postgres dataset: {exc}",
                hint="Verify the DSN, dim_ingredient / ingredient_alias schema, and pg_trgm extension.",
            ) from exc

        aliases: dict[str, tuple[str, bool]] = {}
        collisions: list[str] = []
        for alias, entry_id, is_primary in alias_rows:
            existing = aliases.get(alias)
            if existing is None:
                aliases[alias] = (entry_id, bool(is_primary))
            elif existing[0] != entry_id:
                collisions.append(f"alias '{alias}' of {entry_id} already maps to {existing[0]}")
            elif is_primary and not existing[1]:
                aliases[alias] = (entry_id, True)

        store = cls(
            dsn=dsn,
            entries=entries,
            aliases=aliases,
            warnings=[],
            collisions=collisions,
            meta=meta,
        )
        store._conn_factory = psycopg
        return store

    # ---------------------------------------------------------------- lookups

    def resolve_alias(self, normalized: str) -> tuple[Entry, bool] | None:
        hit = self.aliases.get(normalized)
        if hit is None:
            return None
        return self.entries[hit[0]], hit[1]

    def get_additive(self, code: str) -> Entry | None:
        entry = self.entries.get(code)
        return entry if entry is not None and entry.type == "additive" else None

    def counts(self) -> dict:
        ingredients = sum(1 for e in self.entries.values() if e.type == "ingredient")
        return {
            "ingredients": ingredients,
            "additives": len(self.entries) - ingredients,
            "aliases": len(self.aliases),
        }

    # ---------------------------------------------------------------- SQL hot-path

    @staticmethod
    def batch_exact_sql() -> str:
        """SQL template for batched exact-alias lookup.

        Expected to be prepared once per connection and executed with a
        list parameter. Exposed as a module-level helper so tests can
        snapshot the statement without a live DB.
        """
        return (
            "SELECT alias, entry_id, is_primary "
            "FROM ingredient_alias WHERE alias = ANY(%s)"
        )

    @staticmethod
    def fuzzy_candidates_sql(threshold: float = 0.3, limit: int = 5) -> str:
        """SQL template for pg_trgm similarity lookup.

        The `%` operator uses the GIN trigram index (threshold set by
        `pg_trgm.similarity_threshold`); `<->` orders by distance so
        the closest N candidates come first.
        """
        if not 0.0 < threshold < 1.0:
            raise ValueError("threshold must be in (0, 1)")
        if limit < 1:
            raise ValueError("limit must be >= 1")
        return (
            "SELECT alias, entry_id, is_primary, 1 - (alias <-> %s) AS similarity "
            "FROM ingredient_alias "
            f"WHERE alias %% %s AND 1 - (alias <-> %s) >= {threshold:g} "
            "ORDER BY alias <-> %s "
            f"LIMIT {int(limit)}"
        )

    def batch_exact(self, aliases: Iterable[str]) -> dict[str, tuple[str, bool]]:
        """Return `{alias: (entry_id, is_primary)}` for the aliases that
        exist. Uses the batched SQL when a connection is available,
        otherwise falls back to the in-memory dict."""
        lookup = list(dict.fromkeys(aliases))  # preserve order, dedupe
        if not lookup:
            return {}
        if self._conn_factory is None:
            return {a: self.aliases[a] for a in lookup if a in self.aliases}
        with self._conn_factory.connect(self.dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(self.batch_exact_sql(), (lookup,))
                return {alias: (entry_id, bool(is_primary)) for alias, entry_id, is_primary in cur.fetchall()}

    def fuzzy_candidates(
        self, needle: str, *, threshold: float = 0.3, limit: int = 5
    ) -> list[tuple[str, str, float]]:
        """Return `[(alias, entry_id, similarity), ...]` sorted by
        similarity desc. Uses the pg_trgm GIN index when connected;
        when offline, falls back to a Python-side difflib scan over the
        in-memory `fuzzy_names` (behaves like `DatasetStore`)."""
        if not needle:
            return []
        if self._conn_factory is not None:
            with self._conn_factory.connect(self.dsn) as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        self.fuzzy_candidates_sql(threshold=threshold, limit=limit),
                        (needle, needle, needle, needle),
                    )
                    return [
                        (alias, entry_id, float(similarity))
                        for alias, entry_id, _is_primary, similarity in cur.fetchall()
                    ]
        # Offline fallback — only exercised in unit tests.
        import difflib  # local to keep the stdlib-only import tree flat

        scored = [
            (a, self.aliases[a][0], difflib.SequenceMatcher(None, needle, a).ratio())
            for a in self.fuzzy_names
        ]
        scored.sort(key=lambda t: t[2], reverse=True)
        return [row for row in scored if row[2] >= threshold][:limit]


# ---------------------------------------------------------------- helpers


def _as_list(value: Any) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError:
            return [value]
        return parsed if isinstance(parsed, list) else [parsed]
    return [value]


def _fingerprint(entries: dict[str, Entry]) -> str:
    """Stable hash of the dataset contents. Equivalent to DatasetStore's
    fingerprint so the telemetry `dataset_fingerprint` dim is consistent
    whether the dataset came from JSON/SQLite or Postgres."""
    payload = json.dumps(
        [e.to_record() for _id, e in sorted(entries.items())],
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
