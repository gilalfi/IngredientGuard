"""Local dataset store.

Supported sources (auto-detected from the path):
  * a directory containing `ingredients.json` and/or `additives.json` (the sample layout)
  * a single `.json` file with `ingredients` and/or `additives` arrays (ingest output)
  * a `.sqlite` / `.db` file produced by `ingredientguard build-db`

All aliases are normalized with `normalize.normalize_text`, the same function used on label
text, so matching is symmetric by construction.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from .errors import DatasetError
from .normalize import find_e_number, normalize_text

SCHEMA_VERSION = 1
VALID_RISKS = ("low", "unrated", "moderate", "high")


@dataclass(frozen=True)
class Entry:
    type: str  # "ingredient" | "additive"
    id: str  # "ig:sugar" for ingredients, canonical E-number ("E330") for additives
    name: str
    category: str
    nova: int
    flags: tuple[str, ...] = ()
    synonyms: tuple[str, ...] = ()
    risk: str | None = None
    function: str | None = None
    source: str = "sample"

    def to_dict(self) -> dict:
        out = {
            "type": self.type, "id": self.id, "name": self.name, "category": self.category,
            "nova": self.nova, "flags": list(self.flags), "source": self.source,
        }
        if self.type == "additive":
            out["risk"] = self.risk
            out["function"] = self.function
        return out

    def to_record(self) -> dict:
        """Serializable form used by JSON export and the SQLite builder."""
        rec = self.to_dict()
        rec["synonyms"] = list(self.synonyms)
        return rec


@dataclass
class DatasetStore:
    entries: dict[str, Entry]
    meta: dict = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.aliases: dict[str, tuple[str, bool]] = {}
        self.collisions: list[str] = []
        for entry_id in sorted(self.entries, key=lambda i: (self.entries[i].type != "ingredient", i)):
            entry = self.entries[entry_id]
            self._add_alias(entry.name, entry_id, primary=True)
            for syn in entry.synonyms:
                self._add_alias(syn, entry_id, primary=False)
            if entry.type == "additive":
                self._add_alias(entry.id, entry_id, primary=False)
        self.fuzzy_names: list[str] = sorted(self.aliases)
        self.sorted_token_index: dict[str, list[str]] = {}
        for alias in self.fuzzy_names:
            key = " ".join(sorted(alias.split()))
            self.sorted_token_index.setdefault(key, []).append(alias)
        self.sorted_token_keys: list[str] = sorted(self.sorted_token_index)
        self.fingerprint = _fingerprint(self.entries)
        self.version = f"{self.meta.get('version', 'unversioned')}+{self.fingerprint[:12]}"

    def _add_alias(self, alias: str, entry_id: str, primary: bool) -> None:
        key = normalize_text(alias)
        if not key:
            return
        existing = self.aliases.get(key)
        if existing is None:
            self.aliases[key] = (entry_id, primary)
        elif existing[0] != entry_id:
            self.collisions.append(f"alias '{key}' of {entry_id} already maps to {existing[0]}")
        elif primary and not existing[1]:
            self.aliases[key] = (entry_id, True)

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
        return {"ingredients": ingredients, "additives": len(self.entries) - ingredients, "aliases": len(self.aliases)}

    # ---------------------------------------------------------------- loading

    @classmethod
    def load(cls, path: str | Path) -> "DatasetStore":
        p = Path(path).expanduser()
        if not p.exists():
            raise DatasetError(
                f"Dataset not found at '{p}'.",
                hint="Set `ingredientGuard.datasetPath` (or --dataset) to data/samples, a .json export or a .sqlite file.",
            )
        if p.is_dir():
            return cls._load_dir(p)
        if p.suffix.lower() in (".sqlite", ".db", ".sqlite3"):
            return cls._load_sqlite(p)
        if p.suffix.lower() == ".json":
            data = _read_json(p)
            return cls.from_records(data.get("ingredients", []), data.get("additives", []), _meta(data, p))
        raise DatasetError(f"Unsupported dataset file type '{p.suffix}'.", hint="Use a directory, .json or .sqlite dataset.")

    @classmethod
    def _load_dir(cls, p: Path) -> "DatasetStore":
        ing_path, add_path = p / "ingredients.json", p / "additives.json"
        if not ing_path.exists() and not add_path.exists():
            raise DatasetError(
                f"No ingredients.json or additives.json found in '{p}'.",
                hint="Point the dataset path at data/samples or a built dataset file.",
            )
        ing = _read_json(ing_path) if ing_path.exists() else {}
        add = _read_json(add_path) if add_path.exists() else {}
        meta = _meta(ing or add, p)
        return cls.from_records(ing.get("ingredients", []), add.get("additives", []), meta)

    @classmethod
    def _load_sqlite(cls, p: Path) -> "DatasetStore":
        try:
            con = sqlite3.connect(f"file:{p.as_posix()}?mode=ro", uri=True)
            try:
                rows = con.execute(
                    "SELECT type, id, name, category, nova, flags, synonyms, risk, function, source FROM entries"
                ).fetchall()
                meta = dict(con.execute("SELECT key, value FROM meta").fetchall())
            finally:
                con.close()
        except sqlite3.Error as exc:
            raise DatasetError(f"Could not read SQLite dataset '{p}': {exc}", hint="Rebuild it with `ingredientguard build-db`.") from exc
        ingredients, additives = [], []
        for t, i, name, cat, nova, flags, syns, risk, function, source in rows:
            rec = {"id": i, "name": name, "category": cat, "nova": nova, "flags": json.loads(flags),
                   "synonyms": json.loads(syns), "risk": risk, "function": function, "source": source}
            if t == "additive":
                rec["code"] = i
                additives.append(rec)
            else:
                ingredients.append(rec)
        return cls.from_records(ingredients, additives, meta)

    @classmethod
    def from_records(cls, ingredients: list, additives: list, meta: dict | None = None) -> "DatasetStore":
        warnings: list[str] = []
        entries: dict[str, Entry] = {}
        for rec in ingredients:
            entry = _ingredient_entry(rec, warnings)
            if entry is not None:
                _put(entries, entry, warnings)
        for rec in additives:
            entry = _additive_entry(rec, warnings)
            if entry is not None:
                _put(entries, entry, warnings)
        if not entries:
            raise DatasetError("Dataset contains no valid entries.", hint="Check the dataset files against docs/datasets.md.")
        return cls(entries=entries, meta=meta or {}, warnings=warnings)

    # ---------------------------------------------------------------- export

    def to_json_dict(self) -> dict:
        ing = [e.to_record() for e in self.entries.values() if e.type == "ingredient"]
        add = [e.to_record() for e in self.entries.values() if e.type == "additive"]
        for rec in add:
            rec["code"] = rec.pop("id")
        return {"schema_version": SCHEMA_VERSION, "version": self.meta.get("version", "unversioned"),
                "source": self.meta.get("source", ""), "ingredients": ing, "additives": add}

    def write_sqlite(self, out: str | Path) -> Path:
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        if out.exists():
            out.unlink()
        con = sqlite3.connect(out)
        try:
            con.executescript(
                """
                CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE entries (
                    type TEXT NOT NULL, id TEXT PRIMARY KEY, name TEXT NOT NULL, category TEXT NOT NULL,
                    nova INTEGER NOT NULL, flags TEXT NOT NULL, synonyms TEXT NOT NULL,
                    risk TEXT, function TEXT, source TEXT NOT NULL
                );
                CREATE TABLE aliases (alias TEXT PRIMARY KEY, entry_id TEXT NOT NULL REFERENCES entries(id), is_primary INTEGER NOT NULL);
                """
            )
            con.executemany(
                "INSERT INTO entries VALUES (?,?,?,?,?,?,?,?,?,?)",
                [(e.type, e.id, e.name, e.category, e.nova, json.dumps(list(e.flags)), json.dumps(list(e.synonyms)),
                  e.risk, e.function, e.source) for e in self.entries.values()],
            )
            con.executemany("INSERT INTO aliases VALUES (?,?,?)",
                            [(a, i, int(p)) for a, (i, p) in sorted(self.aliases.items())])
            meta = {"schema_version": str(SCHEMA_VERSION), "version": str(self.meta.get("version", "unversioned")),
                    "source": str(self.meta.get("source", "")), "fingerprint": self.fingerprint}
            con.executemany("INSERT INTO meta VALUES (?,?)", sorted(meta.items()))
            con.commit()
        finally:
            con.close()
        return out


def merge_stores(stores: list[DatasetStore]) -> DatasetStore:
    """Earlier stores win on duplicate ids, so curated data can take precedence over bulk ingests."""
    entries: dict[str, Entry] = {}
    versions = []
    for store in stores:
        versions.append(str(store.meta.get("version", "unversioned")))
        for entry_id, entry in store.entries.items():
            entries.setdefault(entry_id, entry)
    return DatasetStore(entries=entries, meta={"version": "+".join(versions), "source": "merged"})


def _read_json(p: Path) -> dict:
    try:
        with p.open("r", encoding="utf-8") as fh:
            data = json.load(fh)
    except json.JSONDecodeError as exc:
        raise DatasetError(f"Malformed JSON in '{p}' (line {exc.lineno}, column {exc.colno}): {exc.msg}.") from exc
    except OSError as exc:
        raise DatasetError(f"Could not read '{p}': {exc}") from exc
    if not isinstance(data, dict):
        raise DatasetError(f"'{p}' must contain a JSON object at the top level.")
    return data


def _meta(data: dict, p: Path) -> dict:
    return {"version": data.get("version", "unversioned"), "source": data.get("source", str(p))}


def _put(entries: dict[str, Entry], entry: Entry, warnings: list[str]) -> None:
    if entry.id in entries:
        warnings.append(f"duplicate id '{entry.id}' ignored")
        return
    entries[entry.id] = entry


def _clean_list(value) -> tuple[str, ...]:
    if not isinstance(value, list):
        return ()
    return tuple(dict.fromkeys(str(v).strip() for v in value if str(v).strip()))


def _nova(rec: dict, warnings: list[str], label: str) -> int | None:
    try:
        nova = int(rec.get("nova"))
    except (TypeError, ValueError):
        warnings.append(f"{label}: missing/invalid 'nova', entry skipped")
        return None
    if nova not in (1, 2, 3, 4):
        warnings.append(f"{label}: nova must be 1-4, entry skipped")
        return None
    return nova


def _ingredient_entry(rec, warnings: list[str]) -> Entry | None:
    if not isinstance(rec, dict) or not str(rec.get("name", "")).strip():
        warnings.append("ingredient record without a name skipped")
        return None
    name = str(rec["name"]).strip()
    nova = _nova(rec, warnings, f"ingredient '{name}'")
    if nova is None:
        return None
    entry_id = str(rec.get("id") or f"ig:{normalize_text(name).replace(' ', '-')}")
    return Entry(type="ingredient", id=entry_id, name=name, category=str(rec.get("category", "other")),
                 nova=nova, flags=_clean_list(rec.get("flags")), synonyms=_clean_list(rec.get("synonyms")),
                 source=str(rec.get("source", "sample")))


def _additive_entry(rec, warnings: list[str]) -> Entry | None:
    if not isinstance(rec, dict):
        warnings.append("additive record that is not an object skipped")
        return None
    found = find_e_number(str(rec.get("code", "")))
    if not found:
        warnings.append(f"additive with invalid code '{rec.get('code')}' skipped")
        return None
    code = found[0]
    name = str(rec.get("name") or code).strip()
    nova = _nova({"nova": rec.get("nova", 4)}, warnings, f"additive '{code}'")
    if nova is None:
        return None
    risk = str(rec.get("risk", "unrated")).lower()
    if risk not in VALID_RISKS:
        warnings.append(f"additive '{code}': unknown risk '{risk}', using 'unrated'")
        risk = "unrated"
    return Entry(type="additive", id=code, name=name, category="additive", nova=nova,
                 flags=_clean_list(rec.get("flags")), synonyms=_clean_list(rec.get("synonyms")),
                 risk=risk, function=str(rec.get("function", "unknown")), source=str(rec.get("source", "sample")))


def _fingerprint(entries: dict[str, Entry]) -> str:
    canonical = json.dumps([entries[k].to_record() for k in sorted(entries)], sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
