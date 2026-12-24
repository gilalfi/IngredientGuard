"""Opt-in local telemetry: feeds the BI dashboard, never leaves the machine.

The sidecar is observational only — a failure here must not affect scoring or
latency. See `docs/telemetry.md` (added later in the rollout) for the schema
and privacy model.
"""

from .context import TelemetryContext
from .schema import SCHEMA_VERSION
from .store import open_store

__all__ = ["SCHEMA_VERSION", "TelemetryContext", "open_store"]
