"""Runtime config for the web API, driven by env vars with safe defaults.

Settings are intentionally sparse: the API is stateless, so there is
nothing to configure beyond "where is the dataset", "how big can a
request body get", "how fast can one IP ask us to analyze", and —
added in W9 — "which origins can call /api/analyze from a browser".
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

# 32 kB: enough for very long real labels (5-10× the longest sample) while
# bounding abuse. Enforced at both the middleware layer and by the Pydantic
# model's max_length, so the limit holds even if middleware is bypassed.
MAX_REQUEST_BYTES = 32 * 1024

# Per-IP rate limit for `/api/analyze`. slowapi parses the string; the
# token bucket refills at this rate. Tests pass a tighter config so they
# don't have to blast hundreds of requests to trip the limiter.
DEFAULT_RATE_LIMIT = "60/minute"

# Default CORS allow-list. Empty in production means "no browser origin
# is allowed to call /api/analyze" — curl / server-to-server still work.
# Tests inject an explicit allow-list where they need CORS behaviour.
DEFAULT_ALLOWED_ORIGINS: tuple[str, ...] = ()

# Repo-relative fallbacks: let the API run locally without env vars so
# tests stay hermetic.
_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_DATASET = _REPO_ROOT / "data" / "samples"
_DEFAULT_SNAPSHOTS = _REPO_ROOT / "web" / "api" / "app" / "snapshots"


@dataclass(frozen=True)
class WebConfig:
    dataset_path: Path
    max_request_bytes: int = MAX_REQUEST_BYTES
    rate_limit: str = DEFAULT_RATE_LIMIT
    snapshots_dir: Path = _DEFAULT_SNAPSHOTS
    allowed_origins: tuple[str, ...] = field(default_factory=lambda: DEFAULT_ALLOWED_ORIGINS)
    csp_mode: str = "enforce"  # "enforce" | "report-only"


def _parse_origins(raw: str | None) -> tuple[str, ...]:
    if not raw:
        return DEFAULT_ALLOWED_ORIGINS
    return tuple(o.strip() for o in raw.split(",") if o.strip())


def load_config() -> WebConfig:
    env_path = os.environ.get("INGREDIENTGUARD_DATASET")
    dataset_path = Path(env_path) if env_path else _DEFAULT_DATASET

    raw_bytes = os.environ.get("INGREDIENTGUARD_WEB_MAX_BYTES")
    try:
        max_bytes = int(raw_bytes) if raw_bytes else MAX_REQUEST_BYTES
    except ValueError:
        max_bytes = MAX_REQUEST_BYTES

    rate_limit = os.environ.get("INGREDIENTGUARD_WEB_RATE_LIMIT") or DEFAULT_RATE_LIMIT

    snapshots_env = os.environ.get("INGREDIENTGUARD_WEB_SNAPSHOTS_DIR")
    snapshots_dir = Path(snapshots_env) if snapshots_env else _DEFAULT_SNAPSHOTS

    allowed = _parse_origins(os.environ.get("INGREDIENTGUARD_WEB_ORIGINS"))

    csp_mode_raw = (os.environ.get("INGREDIENTGUARD_CSP_MODE") or "enforce").lower()
    csp_mode = "report-only" if csp_mode_raw == "report-only" else "enforce"

    return WebConfig(
        dataset_path=dataset_path,
        max_request_bytes=max_bytes,
        rate_limit=rate_limit,
        snapshots_dir=snapshots_dir,
        allowed_origins=allowed,
        csp_mode=csp_mode,
    )
