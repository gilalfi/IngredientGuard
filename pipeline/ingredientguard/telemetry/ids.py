"""ULID helper: 26-char Crockford base32, time-ordered, stdlib only.

Used as session and (later) event identifiers. We prefer ULID over UUIDv4 so
rows written in the same session are naturally ordered by id, which keeps
range scans on `fact_ui_event` cheap.
"""
from __future__ import annotations

import os
import time

_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def new_ulid(now_ms: int | None = None) -> str:
    """Return a 26-character ULID string.

    `now_ms` is the 48-bit millisecond timestamp (UTC). Exposed for tests only.
    """
    if now_ms is None:
        now_ms = time.time_ns() // 1_000_000
    if not 0 <= now_ms < (1 << 48):
        raise ValueError("now_ms out of range for 48-bit ULID timestamp")
    rand = int.from_bytes(os.urandom(10), "big")  # 80 bits
    value = (now_ms << 80) | rand
    chars = []
    for _ in range(26):
        chars.append(_ALPHABET[value & 0x1F])
        value >>= 5
    return "".join(reversed(chars))
