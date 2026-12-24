"""Long-lived telemetry sidecar.

Invoked as:

    python -m ingredientguard.telemetry.sidecar <store_path> [retention_days]

Reads newline-delimited JSON events from stdin and persists them through
`SqlWriter` / `Collector`. Shuts down cleanly on EOF or SIGTERM.

Stdin protocol
--------------
* Event line  : a JSON object. Empty / malformed lines are skipped.
* Control line: `__IG_CONTROL__ {"command": "..."}`
                Currently supported:
                  - `reset` : delete all facts + dim_session + dim_health_profile
                              while preserving dim_dataset and dim_dataset_entry
                              so future lineage inserts still have FK targets.

Startup bookkeeping (Step 8)
----------------------------
On startup the sidecar runs retention + VACUUM maintenance:
  * Delete fact rows older than `retention_days` (fact children cascade).
  * Delete orphan dim_session / dim_health_profile rows.
  * Run VACUUM when `meta.last_vacuum_at` is missing or older than 7 days;
    then update `meta.last_vacuum_at`.
All bookkeeping happens outside the ingest loop so the ingest hot path
stays short.
"""
from __future__ import annotations

import json
import signal
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from .collector import Collector
from .store import open_store
from .writer import SqlWriter

DEFAULT_RETENTION_DAYS = 90
VACUUM_INTERVAL_DAYS = 7
CONTROL_PREFIX = "__IG_CONTROL__"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.") + f"{datetime.now(timezone.utc).microsecond // 1000:03d}Z"


# ---------------------------------------------------------------- retention

def _prune_retention(conn, retention_days: int, now_iso: str) -> None:
    """Delete fact rows older than `retention_days` and orphan dims.

    Children of fact_analysis cascade; fact_ui_event and fact_collector_health
    are pruned by their own occurred_at / window_ended_at columns.
    """
    cutoff_days = max(1, int(retention_days))
    params = {"cutoff": cutoff_days}
    conn.execute(
        f"DELETE FROM fact_analysis WHERE completed_at < datetime('now', '-{cutoff_days} days')",
    )
    conn.execute(
        f"DELETE FROM fact_ui_event WHERE occurred_at < datetime('now', '-{cutoff_days} days')",
    )
    conn.execute(
        f"DELETE FROM fact_collector_health WHERE window_ended_at < datetime('now', '-{cutoff_days} days')",
    )
    conn.execute(
        """
        DELETE FROM dim_session WHERE session_id NOT IN (
            SELECT session_id FROM fact_analysis
            UNION SELECT session_id FROM fact_ui_event
            UNION SELECT session_id FROM fact_collector_health
        )
        """
    )
    conn.execute(
        """
        DELETE FROM dim_health_profile WHERE profile_fingerprint NOT IN (
            SELECT profile_fingerprint FROM fact_analysis
        )
        """
    )
    conn.commit()
    _ = params  # (kept for future parameterized variants)


def _maybe_vacuum(conn, now_iso: str) -> None:
    """VACUUM when `meta.last_vacuum_at` is missing or stale; update meta."""
    row = conn.execute("SELECT value FROM meta WHERE key = 'last_vacuum_at'").fetchone()
    if row is not None:
        stale = conn.execute(
            f"SELECT datetime(?) < datetime('now', '-{VACUUM_INTERVAL_DAYS} days')",
            (row["value"],),
        ).fetchone()[0]
        if not stale:
            return
    # VACUUM cannot run inside a transaction.
    conn.commit()
    conn.execute("VACUUM")
    conn.execute(
        "INSERT INTO meta (key, value) VALUES ('last_vacuum_at', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (now_iso,),
    )
    conn.commit()


# ---------------------------------------------------------------- control

def _handle_control(conn, payload: str) -> None:
    try:
        msg = json.loads(payload)
    except json.JSONDecodeError:
        sys.stderr.write("telemetry sidecar: skipping malformed control line\n")
        return
    if not isinstance(msg, dict):
        return
    command = msg.get("command")
    if command == "reset":
        _reset_preserving_datasets(conn)
    else:
        sys.stderr.write(f"telemetry sidecar: unknown control command {command!r}\n")


def _reset_preserving_datasets(conn) -> None:
    """Clear-telemetry: wipe facts + session/profile dims, keep dataset dims
    so subsequent lineage inserts still satisfy their composite FK."""
    conn.commit()
    conn.execute("BEGIN")
    try:
        for table in (
            "fact_collector_health",
            "fact_ui_event",
            "fact_alert",
            "fact_ingredient_lineage",
            "fact_score_breakdown",
            "fact_analysis",
            "dim_session",
            "dim_health_profile",
        ):
            conn.execute(f"DELETE FROM {table}")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    # VACUUM is outside the transaction; refresh meta too so the next
    # scheduled vacuum doesn't immediately re-run.
    conn.execute("VACUUM")
    conn.execute(
        "INSERT INTO meta (key, value) VALUES ('last_vacuum_at', ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (_utc_now_iso(),),
    )
    conn.commit()


# ---------------------------------------------------------------- entrypoint

def main(argv: Optional[list[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        sys.stderr.write("usage: python -m ingredientguard.telemetry.sidecar <store_path> [retention_days]\n")
        return 2
    store_path = Path(argv[0])
    retention_days = DEFAULT_RETENTION_DAYS
    if len(argv) >= 2:
        try:
            retention_days = max(1, int(argv[1]))
        except (TypeError, ValueError):
            pass

    conn = open_store(store_path)
    try:
        now_iso = _utc_now_iso()
        _prune_retention(conn, retention_days, now_iso)
        _maybe_vacuum(conn, now_iso)
    except Exception as exc:  # noqa: BLE001
        sys.stderr.write(f"telemetry sidecar: startup maintenance failed: {exc}\n")

    writer = SqlWriter(conn)
    collector = Collector(writer)
    collector.start()

    def _shutdown(*_: object) -> None:
        collector.close()
        try:
            conn.close()
        except Exception:
            pass
        sys.exit(0)

    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            signal.signal(sig, _shutdown)
        except (ValueError, OSError):
            pass

    try:
        for raw in sys.stdin:
            line = raw.strip()
            if not line:
                continue
            if line.startswith(f"{CONTROL_PREFIX} "):
                collector.close()  # drain pending events before structural change
                try:
                    _handle_control(conn, line[len(CONTROL_PREFIX) + 1 :])
                finally:
                    collector = Collector(writer)
                    collector.start()
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                sys.stderr.write("telemetry sidecar: skipping malformed JSON line\n")
                continue
            if isinstance(event, dict):
                collector.emit(event)
    finally:
        collector.close()
        try:
            conn.close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
