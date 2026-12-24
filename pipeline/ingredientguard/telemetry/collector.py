"""In-process telemetry collector.

A tiny, bounded, non-blocking event queue sitting between the thing that
produces events (engine code, sidecar stdin reader) and the thing that
persists them (sink callable). It guarantees:

* `emit()` never blocks, never raises, and never affects the caller's
  latency. If the queue is full, the event is dropped and the drop counter
  is incremented — the hot path is protected.
* Events are batched and handed to the sink by a daemon flusher thread,
  either every `flush_interval_ms` or immediately when the queue is full.
* Sink errors increment `flush_errors` and are otherwise swallowed. One
  broken sink call must not stop subsequent events from being delivered.
* `close()` drains any remaining events, stops the flusher, and returns
  a health snapshot suitable for `collector_health` emission.

The sink is a `Callable[[list[dict]], None]`. In Step 4 it is a stub (see
`sidecar.py`); Step 7 wires the real SQL writer.
"""
from __future__ import annotations

import queue
import threading
from dataclasses import dataclass
from typing import Callable, Optional


Sink = Callable[[list[dict]], None]


@dataclass(frozen=True)
class Health:
    enqueued: int
    flushed: int
    dropped: int
    flush_errors: int


class Collector:
    def __init__(
        self,
        sink: Sink,
        *,
        maxsize: int = 1024,
        flush_interval_ms: int = 200,
        batch_size: int = 256,
    ) -> None:
        if maxsize < 1:
            raise ValueError("maxsize must be >= 1")
        if flush_interval_ms < 1:
            raise ValueError("flush_interval_ms must be >= 1")
        self._sink = sink
        self._q: "queue.Queue[dict]" = queue.Queue(maxsize=maxsize)
        self._flush_interval = flush_interval_ms / 1000.0
        self._batch_size = batch_size
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._enqueued = 0
        self._flushed = 0
        self._dropped = 0
        self._flush_errors = 0

    # ---- lifecycle ----

    def start(self) -> None:
        if self._thread is not None:
            return
        self._thread = threading.Thread(
            target=self._run, name="ig-telemetry-flusher", daemon=True
        )
        self._thread.start()

    def close(self, *, timeout: float = 2.0) -> Health:
        """Stop the flusher, drain the remaining queue synchronously, and
        return a final health snapshot."""
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=timeout)
            self._thread = None
        self._drain_once()
        return self.health()

    # ---- producer side ----

    def emit(self, event: dict) -> None:
        """Non-blocking enqueue. Drops on full; never raises."""
        try:
            self._q.put_nowait(event)
        except queue.Full:
            with self._lock:
                self._dropped += 1
            return
        with self._lock:
            self._enqueued += 1

    # ---- consumer side ----

    def _run(self) -> None:
        while not self._stop.is_set():
            batch = self._collect_batch(timeout=self._flush_interval)
            if batch:
                self._deliver(batch)

    def _collect_batch(self, *, timeout: float) -> list[dict]:
        batch: list[dict] = []
        try:
            first = self._q.get(timeout=timeout)
        except queue.Empty:
            return batch
        batch.append(first)
        # Drain whatever is already queued, up to batch_size.
        while len(batch) < self._batch_size:
            try:
                batch.append(self._q.get_nowait())
            except queue.Empty:
                break
        return batch

    def _drain_once(self) -> None:
        # Synchronous final drain called from close(), on the caller thread.
        while True:
            batch: list[dict] = []
            while len(batch) < self._batch_size:
                try:
                    batch.append(self._q.get_nowait())
                except queue.Empty:
                    break
            if not batch:
                return
            self._deliver(batch)

    def _deliver(self, batch: list[dict]) -> None:
        try:
            self._sink(batch)
        except Exception:
            with self._lock:
                self._flush_errors += 1
            return
        with self._lock:
            self._flushed += len(batch)

    # ---- introspection ----

    def health(self) -> Health:
        with self._lock:
            return Health(
                enqueued=self._enqueued,
                flushed=self._flushed,
                dropped=self._dropped,
                flush_errors=self._flush_errors,
            )

    def qsize(self) -> int:
        return self._q.qsize()
