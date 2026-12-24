"""Collector unit tests.

Covers the two invariants Step 4 is responsible for:
  * `emit()` never blocks and drops cleanly when full; the drop counter is
    the source of truth for `collector_health.events_dropped`.
  * Flushes reach the sink in order; sink errors do not stop subsequent
    deliveries; `close()` drains whatever is left.
"""
from __future__ import annotations

import threading
import time

import pytest

from ingredientguard.telemetry.collector import Collector


# ---------- helpers ----------


class RecordingSink:
    def __init__(self, *, fail_first_n: int = 0, delay: float = 0.0) -> None:
        self.batches: list[list[dict]] = []
        self._fail_remaining = fail_first_n
        self._delay = delay
        self._lock = threading.Lock()

    def __call__(self, batch: list[dict]) -> None:
        if self._delay:
            time.sleep(self._delay)
        with self._lock:
            if self._fail_remaining > 0:
                self._fail_remaining -= 1
                raise RuntimeError("sink failing on purpose")
            self.batches.append(list(batch))

    @property
    def total(self) -> int:
        with self._lock:
            return sum(len(b) for b in self.batches)


def _wait_until(pred, *, timeout: float = 2.0, interval: float = 0.01) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if pred():
            return True
        time.sleep(interval)
    return pred()


# ---------- constructor guards ----------


def test_rejects_invalid_config():
    with pytest.raises(ValueError):
        Collector(lambda _b: None, maxsize=0)
    with pytest.raises(ValueError):
        Collector(lambda _b: None, flush_interval_ms=0)


# ---------- drop accounting ----------


def test_drop_counter_tracks_queue_overflow():
    # Sink that never gets called: no thread started, queue fills and drops.
    sink = RecordingSink()
    c = Collector(sink, maxsize=4)
    for i in range(10):
        c.emit({"i": i})
    h = c.health()
    assert h.enqueued == 4
    assert h.dropped == 6
    assert h.flushed == 0
    assert h.flush_errors == 0


def test_emit_never_raises_even_when_sink_would_fail():
    sink = RecordingSink(fail_first_n=100)  # would always fail if called
    c = Collector(sink, maxsize=2)
    # emit must be synchronous and non-throwing regardless of sink health
    for i in range(5):
        c.emit({"i": i})
    # we never started the thread, so sink hasn't been touched yet
    assert c.health().flush_errors == 0


# ---------- flushing ----------


def test_flusher_delivers_events_in_batches():
    sink = RecordingSink()
    c = Collector(sink, maxsize=1024, flush_interval_ms=20, batch_size=16)
    c.start()
    try:
        for i in range(50):
            c.emit({"i": i})
        assert _wait_until(lambda: sink.total >= 50)
    finally:
        h = c.close()
    assert sink.total == 50
    assert h.dropped == 0
    assert h.flushed == 50
    # Events arrived in order within the sum-of-batches.
    flat = [e["i"] for batch in sink.batches for e in batch]
    assert flat == list(range(50))


def test_sink_errors_counted_but_do_not_stop_delivery():
    sink = RecordingSink(fail_first_n=2)
    c = Collector(sink, maxsize=1024, flush_interval_ms=10, batch_size=1)
    c.start()
    try:
        for i in range(5):
            c.emit({"i": i})
            time.sleep(0.02)  # force batches of ~1
        assert _wait_until(lambda: sink.total >= 3)
    finally:
        h = c.close()
    # First two batches raised → those events are lost but counted as errors;
    # subsequent batches flow.
    assert h.flush_errors == 2
    assert h.flushed == sink.total
    assert h.flushed >= 3


def test_close_drains_remaining_events_synchronously():
    sink = RecordingSink()
    # Long flush interval so the daemon thread will not drain on its own
    # before close() is called.
    c = Collector(sink, maxsize=1024, flush_interval_ms=5000, batch_size=1024)
    c.start()
    for i in range(7):
        c.emit({"i": i})
    # Give the thread a moment but not enough to tick the interval.
    time.sleep(0.05)
    h = c.close(timeout=1.0)
    assert sink.total == 7
    assert h.flushed == 7
    assert h.dropped == 0


def test_flusher_thread_exits_on_close():
    sink = RecordingSink()
    c = Collector(sink, flush_interval_ms=10)
    c.start()
    thread = c._thread  # noqa: SLF001 — inspecting internal lifecycle
    assert thread is not None and thread.is_alive()
    c.close()
    assert not thread.is_alive()


def test_start_is_idempotent():
    sink = RecordingSink()
    c = Collector(sink)
    c.start()
    thread = c._thread  # noqa: SLF001
    c.start()
    assert c._thread is thread  # noqa: SLF001 — no second thread created
    c.close()
