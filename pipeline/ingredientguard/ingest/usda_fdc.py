"""USDA FoodData Central ingest.

Input: `food.csv` and `food_category.csv` from the FDC "Full Download" CSV bundle
(Foundation Foods / SR Legacy). Each food becomes an ingredient entry; NOVA tier and flags
are derived from the FDC food category via CATEGORY_RULES (documented, deterministic).

Load-bearing contracts:
  * `food.csv` is **streamed row-by-row** via `csv.DictReader` so a 250 MB
    file never materialises as a Python list — critical when running
    inside the data-pipeline workflow on a shared runner.
  * `_names(description)` emits **only** the reversed-tail form as a
    synonym (``"whole-grain wheat flour"`` from ``"wheat flour,
    whole-grain"``). Previously it also exported ``parts[0]`` (the
    bare ``"wheat flour"``) as a second synonym, which caused every
    FDC row beginning with that head to share an alias and collapsed
    thousands of distinct entries into alias collisions.
  * `CATEGORY_RULES` is the first classifier; keyword-specific overrides
    below (oil / grain / sweetener / trans-fat / sodium) run after and
    layer specific flags on top of the category defaults.
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterator

from ..errors import DatasetError
from ..store import DatasetStore

# FDC food_category.description -> (category, nova, flags)
CATEGORY_RULES: dict[str, tuple[str, int, tuple[str, ...]]] = {
    "Vegetables and Vegetable Products": ("vegetable", 1, ("whole_food",)),
    "Fruits and Fruit Juices": ("fruit", 1, ("whole_food",)),
    "Legumes and Legume Products": ("legume", 1, ("whole_food",)),
    "Nut and Seed Products": ("nut_seed", 1, ("whole_food",)),
    "Cereal Grains and Pasta": ("grain", 1, ()),
    "Spices and Herbs": ("spice_herb", 1, ()),
    "Dairy and Egg Products": ("dairy", 1, ("dairy",)),
    "Poultry Products": ("meat", 1, ("whole_food",)),
    "Beef Products": ("meat", 1, ("whole_food",)),
    "Pork Products": ("meat", 1, ("whole_food",)),
    "Finfish and Shellfish Products": ("fish", 1, ("whole_food",)),
    "Fats and Oils": ("fat_oil", 2, ("refined_oil",)),
    "Sweets": ("sweetener", 2, ("added_sugar",)),
    "Baked Products": ("baked", 3, ()),
    "Soups, Sauces, and Gravies": ("prepared", 3, ()),
    "Snacks": ("snack", 4, ("ultra_processed_marker",)),
    "Beverages": ("beverage", 3, ()),
    "Sausages and Luncheon Meats": ("meat", 4, ("ultra_processed_marker", "sodium")),
}

# Oil keyword rules — layered on top of the "Fats and Oils" category.
# Each tuple is (substring, extra flags, remove flags). Specific oils
# override the generic `refined_oil` flag; palm adds its own badge.
_OIL_KEYWORDS: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    ("olive oil",     ("whole_food",),          ("refined_oil",)),
    ("avocado oil",   ("whole_food",),          ("refined_oil",)),
    ("palm kernel",   ("palm_oil",),            ()),
    ("palm oil",      ("palm_oil",),            ()),
    ("palm fat",      ("palm_oil",),            ()),
    ("coconut oil",   (),                        ("refined_oil",)),  # neutral
)


def _read_csv(path: str | Path) -> Iterator[dict]:
    """Stream a CSV as `dict` rows. Opened in text mode with UTF-8 sig
    tolerance to match the FDC distribution. Caller owns iteration order."""
    try:
        fh = Path(path).open("r", encoding="utf-8-sig", newline="")
    except OSError as exc:
        raise DatasetError(f"Could not read '{path}': {exc}") from exc
    try:
        yield from csv.DictReader(fh)
    finally:
        fh.close()


def _names(description: str) -> tuple[str, list[str]]:
    """Return the canonical lowercased name and a short list of synonyms.

    FDC descriptions often read ``"Wheat flour, whole-grain"`` — a
    comma-separated noun + qualifier pair. We emit the reversed phrase
    (``"whole-grain wheat flour"``) as a synonym so a user label of
    ``"whole-grain wheat flour"`` matches the entry exactly. We
    deliberately do **not** emit the bare head (``parts[0]``) as a
    synonym, which would cause every FDC row sharing the head to
    collide on the same alias.
    """
    desc = " ".join(description.split()).strip().lower()
    parts = [p.strip() for p in desc.split(",") if p.strip()]
    synonyms: list[str] = []
    if len(parts) >= 2:
        reversed_phrase = " ".join(parts[1:] + parts[:1]).strip()
        if reversed_phrase and reversed_phrase != desc:
            synonyms.append(reversed_phrase)
    return desc, synonyms


def _apply_keyword_rules(
    category: str,
    base_flags: tuple[str, ...],
    description_lower: str,
) -> tuple[str, list[str]]:
    """Layer keyword-based flag adjustments on top of the category
    default. Exposed as a helper so the rule set is unit-testable
    without a CSV round-trip.
    """
    flags: list[str] = list(base_flags)

    # Oil subrules (fat_oil overrides)
    if category == "fat_oil":
        for keyword, additions, removals in _OIL_KEYWORDS:
            if keyword in description_lower:
                for r in removals:
                    if r in flags:
                        flags.remove(r)
                for a in additions:
                    if a not in flags:
                        flags.append(a)
                break

    # Trans-fat marker — always fires regardless of category.
    if "hydrogenated" in description_lower:
        for extra in ("trans_fat", "ultra_processed_marker"):
            if extra not in flags:
                flags.append(extra)

    # Grain subrules
    if category == "grain":
        if ("whole" in description_lower
                or "brown rice" in description_lower
                or "oat" in description_lower
                or "rolled oats" in description_lower):
            if "whole_grain" not in flags:
                flags.append("whole_grain")
        else:
            if "refined_grain" not in flags:
                flags.append("refined_grain")

    # Dairy with "egg" in description is actually an egg product
    if category == "dairy" and "egg" in description_lower:
        category = "egg"
        flags = ["whole_food"]

    # Sweetener / added-sugar markers
    if any(
        kw in description_lower
        for kw in ("syrup", "high fructose", "sweetened", "cane sugar")
    ):
        if "added_sugar" not in flags:
            flags.append("added_sugar")

    # Sodium heuristic — "salt" in description minus explicit exclusions.
    if (
        "salt" in description_lower
        and "unsalted" not in description_lower
        and "without salt" not in description_lower
        and "salt-free" not in description_lower
    ):
        if "sodium" not in flags:
            flags.append("sodium")

    return category, flags


def ingest_usda(food_csv: str, category_csv: str, data_types: list[str] | None = None) -> DatasetStore:
    categories = {row["id"]: row.get("description", "") for row in _read_csv(category_csv)}
    wanted = {t.strip() for t in (data_types or []) if t.strip()}
    records = []
    for row in _read_csv(food_csv):
        if wanted and row.get("data_type") not in wanted:
            continue
        description = row.get("description", "").strip()
        if not description:
            continue
        cat_desc = categories.get(row.get("food_category_id", ""), "")
        category, nova, flags = CATEGORY_RULES.get(cat_desc, ("other", 3, ("heuristic_nova",)))
        category, flags = _apply_keyword_rules(category, flags, description.lower())
        name, synonyms = _names(description)
        records.append({
            "id": f"fdc:{row['fdc_id']}",
            "name": name,
            "synonyms": synonyms,
            "category": category,
            "nova": nova,
            "flags": sorted(set(flags)),
            "source": "usda-fdc",
        })
    return DatasetStore.from_records(
        records,
        [],
        {"version": "usda-fdc", "source": "USDA FoodData Central (public domain)"},
    )
