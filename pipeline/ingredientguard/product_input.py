"""Input adapters: product JSON (Open Food Facts-style or simple), Markdown, plain files, barcodes."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path

from . import __version__
from .alternatives import normalize_category
from .errors import InputError, NetworkError

OFF_PRODUCT_URL = (
    "https://world.openfoodfacts.org/api/v2/product/{code}.json"
    "?fields=product_name,ingredients_text,ingredients_text_en,ingredients_text_he,"
    "categories_tags,categories,nutriments,serving_size"
)
# Resolution order: prefer locale-specific fields over the generic one, and
# the generic one over the raw list. `_text_he` is used by the Hebrew
# locale table (`pipeline/ingredientguard/locale_tables/he.json`).
_TEXT_KEYS = (
    "ingredients_text_en",
    "ingredients_text_he",
    "ingredients_text",
    "ingredientsText",
    "ingredients",
)

# Subset of Open Food Facts `nutriments` we extract. Keeping the shape
# explicit here (and nullable) keeps the storage layer and downstream
# consumers from having to guard every key. All values are per-100g unless
# `_serving` is appended in the key.
_NUTRIMENT_KEYS = (
    "energy-kj_100g", "energy-kcal_100g",
    "fat_100g", "saturated-fat_100g", "trans-fat_100g",
    "carbohydrates_100g", "sugars_100g",
    "fiber_100g",
    "proteins_100g",
    "salt_100g", "sodium_100g",
)
_FENCE_RE = re.compile(r"```[ \t]*ingredients[ \t]*\r?\n(.*?)```", re.S | re.I)
_LINE_RE = re.compile(r"^[ \t]*[*_]{0,2}ingredients?[*_]{0,2}[ \t]*:[ \t]*[*_]{0,2}[ \t]*(\S.*)$", re.I | re.M)
_HEADING_RE = re.compile(r"^#{1,6}[ \t]*ingredients?[ \t]*\r?\n+((?:(?!#)[^\n]*\S[^\n]*\n?)+)", re.I | re.M)


@dataclass
class ProductInfo:
    name: str | None = None
    category: str | None = None
    barcode: str | None = None
    # Per-100g nutrition values pulled from OFF `nutriments`. Only the
    # keys listed in `_NUTRIMENT_KEYS` are extracted, and each value is
    # kept as `float | None`. Not consumed by the deterministic scorer
    # — surfaced for downstream display (reports, dashboards) and for
    # the dbt marts layer.
    nutriments: dict[str, float | None] | None = None
    # Serving size string as printed on the label (e.g. "30 g (2 cookies)").
    # Free-form — OFF does not enforce a unit, so we keep it verbatim.
    serving_size: str | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def product_from_json(obj) -> tuple[str, ProductInfo]:
    if isinstance(obj, dict) and isinstance(obj.get("product"), dict):
        obj = obj["product"]
    if not isinstance(obj, dict):
        raise InputError("Product JSON must be an object.")
    text = None
    for key in _TEXT_KEYS:
        value = obj.get(key)
        if isinstance(value, str) and value.strip():
            text = value
            break
        if isinstance(value, list) and value:
            parts = [v if isinstance(v, str) else (v.get("text") if isinstance(v, dict) else None) for v in value]
            parts = [p for p in parts if isinstance(p, str) and p.strip()]
            if parts:
                text = ", ".join(parts)
                break
    if text is None:
        raise InputError(
            "No ingredient text found in product JSON.",
            hint="Provide 'ingredients_text' (string) or 'ingredients' (list of strings).",
        )
    category = normalize_category(obj.get("categories_tags") or obj.get("categories") or obj.get("category"))
    info = ProductInfo(
        name=obj.get("product_name") or obj.get("name"),
        category=category,
        barcode=str(obj.get("code") or obj.get("barcode") or "") or None,
        nutriments=_extract_nutriments(obj.get("nutriments")),
        serving_size=_clean_serving_size(obj.get("serving_size") or obj.get("servingSize")),
    )
    return text, info


def _extract_nutriments(raw: object) -> dict[str, float | None] | None:
    """Pull the fixed `_NUTRIMENT_KEYS` subset out of OFF's `nutriments`.

    Returns `None` when the input is missing or has no numeric values —
    lets consumers render "no nutrition data" rather than an empty dict.
    """
    if not isinstance(raw, dict):
        return None
    out: dict[str, float | None] = {}
    any_value = False
    for key in _NUTRIMENT_KEYS:
        value = raw.get(key)
        if value is None:
            out[key] = None
            continue
        if isinstance(value, (int, float)):
            out[key] = float(value)
            any_value = True
            continue
        if isinstance(value, str):
            try:
                out[key] = float(value)
                any_value = True
            except ValueError:
                out[key] = None
            continue
        out[key] = None
    return out if any_value else None


def _clean_serving_size(raw: object) -> str | None:
    if not isinstance(raw, str):
        return None
    trimmed = raw.strip()
    return trimmed or None


def text_from_markdown(markdown: str) -> str:
    for regex in (_FENCE_RE, _LINE_RE, _HEADING_RE):
        m = regex.search(markdown)
        if m and m.group(1).strip():
            return m.group(1).strip()
    raise InputError(
        "No ingredients section found in Markdown.",
        hint="Use an ```ingredients fenced block or a line starting with 'Ingredients:'.",
    )


def load_input_file(path: str | Path) -> tuple[str, ProductInfo, str]:
    p = Path(path)
    try:
        with p.open("r", encoding="utf-8", newline="") as fh:
            content = fh.read()
    except OSError as exc:
        raise InputError(f"Could not read input file '{p}': {exc}") from exc
    suffix = p.suffix.lower()
    if suffix == ".json":
        try:
            obj = json.loads(content)
        except json.JSONDecodeError as exc:
            raise InputError(f"Malformed product JSON in '{p}' (line {exc.lineno}): {exc.msg}.") from exc
        text, info = product_from_json(obj)
        return text, info, "product-json"
    if suffix in (".md", ".markdown"):
        return text_from_markdown(content), ProductInfo(name=p.stem), "markdown"
    return content, ProductInfo(name=p.stem), "file"


def validate_barcode(code: str) -> str:
    digits = re.sub(r"\s+", "", str(code))
    if not re.fullmatch(r"\d{8,14}", digits):
        raise InputError(f"Invalid barcode '{code}'.", hint="Barcodes are 8-14 digits (EAN-8, UPC-A, EAN-13, GTIN-14).")
    return digits


def fetch_barcode(code: str, timeout: float = 10.0, opener=None) -> tuple[str, ProductInfo]:
    """Look a barcode up on Open Food Facts. Requires network access; never needed for local analysis."""
    digits = validate_barcode(code)
    request = urllib.request.Request(
        OFF_PRODUCT_URL.format(code=digits),
        headers={"User-Agent": f"IngredientGuard/{__version__} (open-source VS Code extension)"},
    )
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(request, timeout=timeout) as resp:
            payload = json.loads(resp.read(2_000_000).decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise NetworkError(f"Barcode lookup failed: {exc}", hint="Check your connection or paste the ingredient text instead.") from exc
    except json.JSONDecodeError as exc:
        raise NetworkError("Barcode lookup returned invalid JSON.") from exc
    if payload.get("status") != 1 or not isinstance(payload.get("product"), dict):
        raise InputError(f"Barcode {digits} not found on Open Food Facts.", hint="Paste the ingredient text instead.")
    text, info = product_from_json(payload["product"])
    info.barcode = digits
    return text, info
