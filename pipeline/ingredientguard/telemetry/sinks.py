"""Collectors that forward events out of the engine subprocess.

The VS Code extension spawns the engine for each analysis and separately
runs a long-lived telemetry sidecar. The engine does not talk to the
sidecar directly — that would require a second IPC channel per analysis.
Instead, it writes each event to its own stderr as a prefixed NDJSON line
and the extension's engine-runner tees those lines off and forwards them
to the sidecar.

Non-telemetry stderr (errors, warnings) is unaffected: it lacks the
marker and passes through to the extension's existing error path.
"""
from __future__ import annotations

import json
import sys
from typing import IO

TELEMETRY_STDERR_MARKER = "__IG_TELEMETRY__"


class StderrCollector:
    """Write events as `__IG_TELEMETRY__ {json}\\n` lines to stderr."""

    def __init__(self, stream: IO[str] | None = None) -> None:
        self._stream = stream if stream is not None else sys.stderr

    def emit(self, event: dict) -> None:
        try:
            payload = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
        except (TypeError, ValueError):
            return  # telemetry must never crash the engine
        try:
            self._stream.write(f"{TELEMETRY_STDERR_MARKER} {payload}\n")
            self._stream.flush()
        except Exception:
            return
