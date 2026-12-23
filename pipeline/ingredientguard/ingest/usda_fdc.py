"""USDA FoodData Central ingest.

Input: `food.csv` and `food_category.csv` from the FDC "Full Download" CSV bundle
(Foundation Foods / SR Legacy). Each food becomes an ingredient entry; NOVA tier and flags
are derived from the FDC food category via CATEGORY_RULES (documented, deterministic).
"""
from __future__ import annotations

import csv
from pathlib import Path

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


def _read_csv(path: str | Path) -> list[dict]:
    try:
        with Path(path).open("r", encoding="utf-8-sig", newline="") as fh:
            return list(csv.DictReader(fh))
    except OSError as exc:
        raise DatasetError(f"Could not read '{path}': {exc}") from exc


def _names(description: str) -> tuple[str, list[str]]:
    desc = " ".join(description.split()).strip().lower()
    parts = [p.strip() for p in desc.split(",") if p.strip()]
    synonyms = []
    if len(parts) >= 2:
        synonyms.append(f"{parts[1]} {parts[0]}")  # "wheat flour, whole-grain" -> "whole-grain wheat flour"
        synonyms.append(parts[0] if len(parts) == 2 else f"{parts[0]} {parts[1]}")
    return desc, synonyms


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
        flags = list(flags)
        lower = description.lower()
        if category == "grain":
            flags.append("whole_grain" if ("whole" in lower or "brown" in lower) else "refined_grain")
        if category == "dairy" and "egg" in lower:
            category, flags = "egg", ["whole_food"]
        if "salt" in lower and "unsalted" not in lower and "without salt" not in lower:
            flags.append("sodium")
        name, synonyms = _names(description)
        records.append({"id": f"fdc:{row['fdc_id']}", "name": name, "synonyms": synonyms, "category": category,
                        "nova": nova, "flags": sorted(set(flags)), "source": "usda-fdc"})
    return DatasetStore.from_records(records, [], {"version": "usda-fdc", "source": "USDA FoodData Central (public domain)"})
