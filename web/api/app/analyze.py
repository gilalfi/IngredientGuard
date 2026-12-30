"""`POST /api/analyze` — thin wrapper around `ingredientguard.analyze_text`.

Rules this endpoint enforces:
  * body ≤ `WebConfig.max_request_bytes` (also guarded by middleware so the
    body is not read when oversize);
  * either `text` or `barcode` must be provided (barcode triggers a
    `fetch_barcode` call to Open Food Facts);
  * optional `profile` is coerced through `HealthProfile.from_dict`, which
    validates `strictness` and ignores unknown keys;
  * the request body is **never** logged — only the request shape is
    visible via FastAPI's own error payloads for validation failures.

The returned payload is the engine's report dict with one Sprint-3
addition: `moh_labels` lists any Israel-MoH 2026 red-sticker thresholds
the product crosses (sugar / salt / saturated-fat per 100 g or 100 mL).
Absent entirely when the product carries no usable nutriments.

Note: this module intentionally does NOT use ``from __future__ import
annotations``. The ``@limiter.limit`` decorator from slowapi wraps the
route handler, and older FastAPI releases (<0.130) read string
annotations as unresolved ``ForwardRef``s on wrapped functions —
silently reclassifying the Pydantic body model as a query parameter
and returning 422 for every valid POST. Keeping annotations as real
objects at import time pins the ``req: AnalyzeRequest`` binding as a
``Body()`` dependency regardless of FastAPI version.
"""
from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, model_validator

from ingredientguard.analyze import AnalysisOptions, analyze_text
from ingredientguard.errors import IngredientGuardError, NetworkError
from ingredientguard.matcher import DEFAULT_THRESHOLD
from ingredientguard.product_input import fetch_barcode
from ingredientguard.scoring import HealthProfile

from .config import MAX_REQUEST_BYTES
from .limiter import dynamic_rate_limit, limiter  # noqa: F401 — decorator uses limiter


router = APIRouter(prefix="/api")


# Israel MoH 2026 red-sticker thresholds (per 100 g / 100 mL). Any
# crossed threshold yields a `moh_labels` entry on the response.
MOH_THRESHOLDS: dict[str, tuple[str, float]] = {
    "sugar": ("sugars_100g", 22.5),
    "salt": ("salt_100g", 1.5),
    "saturated_fat": ("saturated-fat_100g", 5.0),
}


class AnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str | None = Field(default=None, min_length=1, max_length=MAX_REQUEST_BYTES)
    barcode: str | None = Field(default=None, pattern=r"^\d{8,14}$")
    threshold: float | None = Field(default=None, ge=0.5, le=1.0)
    profile: dict[str, Any] | None = None
    locale: str | None = Field(default=None, pattern=r"^(auto|en|he|en,he|he,en)$")

    @model_validator(mode="after")
    def _require_text_or_barcode(self):
        if not self.text and not self.barcode:
            raise ValueError("either `text` or `barcode` is required")
        return self


def _compute_moh_labels(nutriments: dict | None) -> list[dict] | None:
    """Scan per-100g/100mL nutriments against the MoH thresholds. Returns
    `None` when nutriments are absent (product came from paste or OFF
    didn't publish values). Returns `[]` when nutriments are present but
    nothing crosses — tells the UI "we checked and it is clean"."""
    if not isinstance(nutriments, dict):
        return None
    labels: list[dict] = []
    has_any_value = False
    for nutrient, (key, threshold) in MOH_THRESHOLDS.items():
        raw = nutriments.get(key)
        if raw is None:
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        has_any_value = True
        if value >= threshold:
            labels.append({
                "nutrient": nutrient,
                "threshold_g_100": threshold,
                "value_g_100": value,
            })
    if not has_any_value:
        return None
    return labels


@router.post("/analyze")
@limiter.limit(dynamic_rate_limit)
def analyze(
    request: Request,
    response: Response,
    req: Annotated[AnalyzeRequest, Body()],
):
    # `req` is annotated with `Body()` explicitly because slowapi's
    # `@limiter.limit` wraps this function, and older FastAPI releases
    # (<0.130) occasionally mis-detect an un-annotated Pydantic model
    # as a query parameter once the signature has been through a
    # decorator. The explicit `Body()` keeps the contract identical
    # across FastAPI versions.
    store = getattr(request.app.state, "store", None)
    if store is None:  # lifespan did not run yet or failed to load
        raise HTTPException(status_code=503, detail="dataset not loaded")
    try:
        profile = HealthProfile.from_dict(req.profile or {})
    except IngredientGuardError as exc:
        raise HTTPException(status_code=400, detail=exc.message) from exc

    options = AnalysisOptions(
        threshold=req.threshold if req.threshold is not None else DEFAULT_THRESHOLD,
        profile=profile,
        locale=req.locale or "auto",
    )

    # Resolve input: text wins when present; barcode falls through to OFF.
    text = req.text
    product_info = None
    source = "text"
    if not text and req.barcode:
        try:
            text, product_info = fetch_barcode(req.barcode)
        except NetworkError as exc:
            raise HTTPException(status_code=502, detail=exc.message) from exc
        except IngredientGuardError as exc:
            raise HTTPException(status_code=404, detail=exc.message) from exc
        source = "barcode"

    try:
        report = analyze_text(text, store, options, product_info, source)
    except IngredientGuardError as exc:
        raise HTTPException(status_code=400, detail=exc.message) from exc

    # Sprint-3 enrichment: MoH 2026 red-sticker labels.
    moh_labels = _compute_moh_labels(report.get("input", {}).get("nutriments"))
    if moh_labels is not None:
        report["moh_labels"] = moh_labels

    return report
