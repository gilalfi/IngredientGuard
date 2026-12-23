"""Open Food Facts taxonomy ingest.

Input: the plain-text taxonomies from the openfoodfacts-server repository
(`taxonomies/ingredients.txt`, `taxonomies/additives.txt`). Format, per entry block
(blocks separated by blank lines):

    < en:parent-id                 parent link(s)
    en:Canonical name, synonym     names per language (first = canonical)
    fr:Nom, synonyme
    property_name:en: value        properties

OFF does not publish NOVA tiers per ingredient, so tiers/flags are derived with the
transparent ancestor rules below and every derived entry carries the `heuristic_nova` flag
unless a specific rule matched. Review docs/datasets.md before relying on bulk ingests.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from ..errors import DatasetError
from ..normalize import find_e_number
from ..store import DatasetStore

_PROP_RE = re.compile(r"^([a-z0-9_]+):([a-z]{2,3}):\s*(.*)$")
_NAME_RE = re.compile(r"^([a-z]{2,3}|xx):\s*(.+)$")

# (ancestor id or name keyword, category, nova, flags) — first match wins, so order matters.
INGREDIENT_RULES: list[tuple[str, str, int, tuple[str, ...]]] = [
    ("hydrogenated", "fat_oil", 4, ("trans_fat", "ultra_processed_marker")),
    ("en:modified-starch", "starch", 4, ("ultra_processed_marker",)),
    ("en:glucose-syrup", "sweetener", 4, ("added_sugar", "ultra_processed_marker")),
    ("en:glucose-fructose-syrup", "sweetener", 4, ("added_sugar", "ultra_processed_marker")),
    ("en:maltodextrins", "sweetener", 4, ("added_sugar", "ultra_processed_marker")),
    ("en:dextrose", "sweetener", 4, ("added_sugar", "ultra_processed_marker")),
    ("en:flavouring", "flavoring", 4, ("ultra_processed_marker",)),
    ("en:protein-isolate", "protein", 4, ("ultra_processed_marker",)),
    ("en:whey", "dairy", 4, ("dairy", "ultra_processed_marker")),
    ("en:palm-oil-and-fat", "fat_oil", 2, ("palm_oil", "refined_oil")),
    ("en:palm-oil", "fat_oil", 2, ("palm_oil", "refined_oil")),
    ("en:sugar", "sweetener", 2, ("added_sugar",)),
    ("en:syrup", "sweetener", 3, ("added_sugar",)),
    ("en:honey", "sweetener", 1, ("added_sugar",)),
    ("en:cheese", "dairy", 3, ("dairy", "sodium")),
    ("en:butter", "dairy", 2, ("dairy",)),
    ("en:milk", "dairy", 1, ("dairy",)),
    ("en:salt", "salt", 2, ("sodium",)),
    ("en:vegetable-oil-and-fat", "fat_oil", 2, ("refined_oil",)),
    ("en:oil-and-fat", "fat_oil", 2, ("refined_oil",)),
    ("en:starch", "starch", 2, ()),
    ("en:flour", "grain", 1, ("refined_grain",)),
    ("en:whole-grain", "grain", 1, ("whole_grain",)),
    ("en:cereal", "grain", 1, ("whole_grain",)),
    ("en:fruit", "fruit", 1, ("whole_food",)),
    ("en:vegetable", "vegetable", 1, ("whole_food",)),
    ("en:legume", "legume", 1, ("whole_food",)),
    ("en:nut", "nut_seed", 1, ("whole_food",)),
    ("en:seed", "nut_seed", 1, ("whole_food",)),
    ("en:egg", "egg", 1, ("whole_food",)),
    ("en:meat", "meat", 1, ("whole_food",)),
    ("en:fish", "fish", 1, ("whole_food",)),
    ("en:spice", "spice_herb", 1, ()),
    ("en:herb", "spice_herb", 1, ()),
    ("en:water", "water", 1, ("neutral",)),
]
COSMETIC_CLASSES = ("color", "colour", "emulsifier", "sweetener", "flavour-enhancer", "flavor-enhancer",
                    "thickener", "gelling", "glazing", "humectant", "bulking", "stabiliser", "stabilizer")
RISK_MAP = {"en:high": "high", "en:moderate": "moderate", "en:no": "low"}


@dataclass
class TaxonomyEntry:
    id: str
    names: dict[str, list[str]] = field(default_factory=dict)
    parents: list[str] = field(default_factory=list)
    props: dict[str, str] = field(default_factory=dict)


def slug_id(lang: str, name: str) -> str:
    s = unicodedata.normalize("NFKD", name)
    s = "".join(c for c in s if not unicodedata.combining(c)).lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return f"{lang}:{s}"


def parse_taxonomy(text: str) -> list[TaxonomyEntry]:
    entries: list[TaxonomyEntry] = []
    names: dict[str, list[str]] = {}
    parents: list[str] = []
    props: dict[str, str] = {}

    def flush() -> None:
        nonlocal names, parents, props
        if names:
            lang, first = next(iter(names.items()))
            entries.append(TaxonomyEntry(slug_id(lang, first[0]), names, parents, props))
        names, parents, props = {}, [], {}

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            flush()
            continue
        if line.startswith("#") or line.startswith(("stopwords:", "synonyms:")):
            continue
        if line.startswith("<"):
            parent = line[1:].strip()
            if ":" in parent:
                lang, name = parent.split(":", 1)
                parents.append(slug_id(lang.strip(), name.strip()))
            continue
        prop = _PROP_RE.match(line)
        if prop:
            props[f"{prop.group(1)}:{prop.group(2)}"] = prop.group(3).strip()
            continue
        name = _NAME_RE.match(line)
        if name:
            values = [v.strip() for v in name.group(2).split(",") if v.strip()]
            if values:
                names.setdefault(name.group(1), []).extend(values)
    flush()
    return entries


def _ancestors(entry_id: str, by_id: dict[str, TaxonomyEntry], cache: dict[str, set[str]]) -> set[str]:
    if entry_id in cache:
        return cache[entry_id]
    cache[entry_id] = set()  # cycle guard
    out: set[str] = set()
    entry = by_id.get(entry_id)
    if entry is not None:
        for parent in entry.parents:
            out.add(parent)
            out |= _ancestors(parent, by_id, cache)
    cache[entry_id] = out
    return out


def _classify(entry: TaxonomyEntry, lineage: set[str], name: str) -> tuple[str, int, tuple[str, ...]]:
    for key, category, nova, flags in INGREDIENT_RULES:
        if key.startswith("en:"):
            if key in lineage:
                return category, nova, flags
        elif key in name.lower():
            return category, nova, flags
    return "other", 3, ("heuristic_nova",)


def ingredients_from_taxonomy(entries: list[TaxonomyEntry], lang: str = "en") -> list[dict]:
    by_id = {e.id: e for e in entries}
    cache: dict[str, set[str]] = {}
    out = []
    for entry in entries:
        names = entry.names.get(lang)
        if not names:
            continue
        lineage = {entry.id} | _ancestors(entry.id, by_id, cache)
        category, nova, flags = _classify(entry, lineage, names[0])
        out.append({"id": entry.id, "name": names[0], "synonyms": names[1:], "category": category,
                    "nova": nova, "flags": list(flags), "source": "openfoodfacts-taxonomy"})
    return out


def additives_from_taxonomy(entries: list[TaxonomyEntry], lang: str = "en") -> list[dict]:
    out = []
    for entry in entries:
        names = entry.names.get(lang) or entry.names.get("xx")
        if not names:
            continue
        code = None
        rest = []
        for name in names:
            found = find_e_number(name)
            if found and code is None and found[1] == 0:
                code = found[0]
                remainder = name[found[2]:].strip(" -:")
                if remainder:
                    rest.append(remainder)
            else:
                rest.append(name)
        if code is None:
            continue
        classes = entry.props.get(f"additives_classes:{lang}", entry.props.get("additives_classes:en", ""))
        first_class = classes.split(",")[0].strip()
        function = first_class.split(":", 1)[-1].replace("-", " ") if first_class else "unknown"
        risk = RISK_MAP.get(entry.props.get("efsa_evaluation_overexposure_risk:en", "").strip(), "unrated")
        nova = 4 if any(c in classes for c in COSMETIC_CLASSES) else 3
        out.append({"code": code, "name": rest[0] if rest else code, "synonyms": rest[1:], "function": function,
                    "risk": risk, "nova": nova, "flags": [], "source": "openfoodfacts-taxonomy"})
    return out


def _read(path: str | Path) -> str:
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise DatasetError(f"Could not read taxonomy '{path}': {exc}") from exc


def ingest_off(ingredients_path: str | None, additives_path: str | None, lang: str = "en") -> DatasetStore:
    ingredients = ingredients_from_taxonomy(parse_taxonomy(_read(ingredients_path)), lang) if ingredients_path else []
    additives = additives_from_taxonomy(parse_taxonomy(_read(additives_path)), lang) if additives_path else []
    return DatasetStore.from_records(ingredients, additives, {"version": "off-taxonomy", "source": "Open Food Facts taxonomies (ODbL)"})
