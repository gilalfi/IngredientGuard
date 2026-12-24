"""Shared slowapi Limiter instance.

The decorator must run at module import time, so the limit string lives
on a mutable module-level cell that `create_app` updates from the active
`WebConfig`. Tests construct a fresh app per module (via `TestClient`),
so the cell stays coherent within a run.

Tests also call `limiter.reset()` between cases to keep per-IP counters
from bleeding across test boundaries (see
`web/api/tests/conftest.py`).
"""
from __future__ import annotations

from slowapi import Limiter
from slowapi.util import get_remote_address

# A mutable cell so `dynamic_rate_limit` can read the current value
# without closing over a specific config object. slowapi expects the
# callable to take either no args or a `key` arg named exactly `key`.
_rate_limit_value: list[str] = ["60/minute"]


def set_rate_limit(value: str) -> None:
    _rate_limit_value[0] = value


def dynamic_rate_limit() -> str:
    return _rate_limit_value[0]


limiter = Limiter(key_func=get_remote_address, headers_enabled=True)
