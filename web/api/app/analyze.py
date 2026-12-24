"""`POST /api/analyze` — thin wrapper around `ingredientguard.analyze_text`.

Rules this endpoint enforces:
  * body ≤ `WebConfig.max_request_bytes` (also guarded by middleware so the
    body is not read when oversize);
  * `text` must be a non-empty string;
  * optional `profile` is coerced through `HealthProfile.from_dict`, which
    validates `strictness` and ignores unknown keys;
  * the request body is **never** logged — only the request shape is
    visible via FastAPI's own error payloads for validation failures.

The returned payload is the engine's report dict verbatim: the API adds
nothing and strips nothing. Parity tests pin this.
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field

from ingredientguard.analyze import AnalysisOptions, analyze_text
from ingredientguard.errors import IngredientGuardError
from ingredientguard.matcher import DEFAULT_THRESHOLD
from ingredientguard.scoring import HealthProfile

from .config import MAX_REQUEST_BYTES
from .limiter import dynamic_rate_limit, limiter  # noqa: F401 — decorator uses limiter


router = APIRouter(prefix="/api")


class AnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(..., min_length=1, max_length=MAX_REQUEST_BYTES)
    threshold: float | None = Field(default=None, ge=0.5, le=1.0)
    profile: dict[str, Any] | None = None
    locale: str | None = Field(default=None, pattern=r"^(auto|en|he|en,he|he,en)$")


@router.post("/analyze")
@limiter.limit(dynamic_rate_limit)
def analyze(req: AnalyzeRequest, request: Request, response: Response):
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
    try:
        report = analyze_text(req.text, store, options)
    except IngredientGuardError as exc:
        raise HTTPException(status_code=400, detail=exc.message) from exc
    return report
