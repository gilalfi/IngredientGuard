"""Per-analysis telemetry context.

Passed by the extension (via the engine runner) into `analyze_text()`. When
absent, the engine takes a byte-identical, instrumentation-free fast path.
When present, `analyze_text()` emits exactly one `AnalysisCompletedEvent` at
the end — nothing is emitted mid-analysis, so there is no observable effect
on report shape.

The context also deduplicates `dataset_snapshot` emission within a session:
the first analysis against a given dataset fingerprint carries the snapshot,
subsequent ones omit it. Dataset entry rows only ever include the entries
referenced by the current analysis so the payload stays small on big
datasets.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol


class EmitProtocol(Protocol):
    def emit(self, event: dict) -> None: ...


@dataclass
class TelemetryContext:
    collector: EmitProtocol
    session_id: str
    extension_version: str = "unknown"
    capture_raw_text: bool = False
    trigger: str = "unknown"
    input_source: str = "unknown"
    cache_outcome: str = "miss"
    spawn_latency_ms: int | None = None
    _seen_datasets: set[str] = field(default_factory=set, repr=False)

    def should_snapshot_dataset(self, fingerprint: str) -> bool:
        """True on the first call for this fingerprint in the session."""
        if fingerprint in self._seen_datasets:
            return False
        self._seen_datasets.add(fingerprint)
        return True
