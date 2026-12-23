"""Cleaner-alternative suggestions.

Two deterministic sources:
  * rule-based swap tips (`alternatives.json`) triggered by flags, additive risk, components, etc.
  * a local product catalog (`<dataset>/products/*.json`): products in the same category that
    score higher under the *same* profile and dataset.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Callable

from .errors import DatasetError
from .normalize import normalize_text, singularize_phrase
from .scoring import HealthProfile, ScoredLeaf

_CATALOG_CACHE: dict[tuple, list[dict]] = {}


def normalize_category(value) -> str | None:
    if isinstance(value, list):
        value = value[0] if value else None
    if not value:
        return None
    first = str(value).split(",")[0].strip()
    if ":" in first:
        first = first.split(":", 1)[1]
    norm = normalize_text(first.replace("-", " "))
    return singularize_phrase(norm) or None


def load_tips(path: Path | None) -> list[dict]:
    if path is None or not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DatasetError(f"Could not read alternatives file '{path}': {exc}") from exc
    tips = data.get("tips", []) if isinstance(data, dict) else []
    return [t for t in tips if isinstance(t, dict) and isinstance(t.get("when"), dict) and t.get("tip")]


def evaluate_tips(tips: list[dict], leaves: list[ScoredLeaf], breakdown: list[dict], summary: dict,
                  profile: HealthProfile) -> list[dict]:
    points = {c["key"]: abs(c["points"]) for c in breakdown}
    out = []
    for tip in tips:
        if _holds(tip["when"], leaves, points, summary, profile):
            out.append({"id": tip.get("id"), "tip": tip["tip"]})
    return out


def _holds(when: dict, leaves: list[ScoredLeaf], points: dict, summary: dict, profile: HealthProfile) -> bool:
    matched = [l for l in leaves if l.match.entry is not None]
    if "flag" in when:
        hits = [l for l in matched if when["flag"] in l.match.entry.flags]
        if not hits or sum(l.weight for l in hits) < float(when.get("min_weight", 0)):
            return False
    if "additive_risk" in when and not any(
        l.match.entry.type == "additive" and l.match.entry.risk == when["additive_risk"] for l in matched
    ):
        return False
    if "component" in when and points.get(when["component"], 0) < float(when.get("min_points", 0.1)):
        return False
    if "max_nova" in when and (summary.get("nova_estimate") or 0) < int(when["max_nova"]):
        return False
    if "max_coverage" in when and summary.get("coverage", 1.0) > float(when["max_coverage"]):
        return False
    if "profile" in when and not getattr(profile, when["profile"], False):
        return False
    return True


def catalog_products(catalog_dir: Path) -> list[dict]:
    from .product_input import product_from_json  # local import keeps module graph acyclic

    products = []
    for path in sorted(catalog_dir.glob("*.json")):
        try:
            obj = json.loads(path.read_text(encoding="utf-8"))
            text, info = product_from_json(obj)
        except Exception:  # a broken fixture must not break analysis of the user's product
            continue
        if info.category:
            products.append({"name": info.name or path.stem, "category": info.category, "text": text, "file": path.name})
    return products


def recommend_products(
    catalog_dir: Path | None,
    category: str | None,
    current_score: int,
    current_name: str | None,
    score_fn: Callable[[str], tuple[int, str]],
    cache_key: tuple,
    limit: int = 3,
) -> list[dict]:
    if catalog_dir is None or not category or not catalog_dir.is_dir():
        return []
    key = (str(catalog_dir.resolve()),) + cache_key
    if key not in _CATALOG_CACHE:
        scored = []
        for product in catalog_products(catalog_dir):
            try:
                score, grade = score_fn(product["text"])
            except Exception:
                continue
            scored.append({**{k: product[k] for k in ("name", "category", "file")}, "score": score, "grade": grade})
        _CATALOG_CACHE[key] = scored
    better = [
        p for p in _CATALOG_CACHE[key]
        if p["category"] == category and p["score"] > current_score and p["name"] != current_name
    ]
    better.sort(key=lambda p: (-p["score"], p["name"]))
    return better[:limit]
