"""Runtime config for the web API, driven by env vars with safe defaults.

Settings are intentionally sparse: the API is stateless, so there is
nothing to configure beyond "where is the dataset" and "how big can a
request body get".
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# 32 kB: enough for very long real labels (5-10× the longest sample) while
# bounding abuse. Enforced at both the middleware layer and by the Pydantic
# model's max_length, so the limit holds even if middleware is bypassed.
MAX_REQUEST_BYTES = 32 * 1024

# Repo-relative fallback: lets the API run locally without env vars so the
# parity tests stay hermetic.
_REPO_ROOT = Path(__file__).resolve().parents[3]
_DEFAULT_DATASET = _REPO_ROOT / "data" / "samples"


@dataclass(frozen=True)
class WebConfig:
    dataset_path: Path
    max_request_bytes: int = MAX_REQUEST_BYTES


def load_config() -> WebConfig:
    env_path = os.environ.get("INGREDIENTGUARD_DATASET")
    dataset_path = Path(env_path) if env_path else _DEFAULT_DATASET
    raw_bytes = os.environ.get("INGREDIENTGUARD_WEB_MAX_BYTES")
    try:
        max_bytes = int(raw_bytes) if raw_bytes else MAX_REQUEST_BYTES
    except ValueError:
        max_bytes = MAX_REQUEST_BYTES
    return WebConfig(dataset_path=dataset_path, max_request_bytes=max_bytes)
