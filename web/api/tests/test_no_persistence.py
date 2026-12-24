"""Hard rules: `/api/analyze` never writes files and never logs request bodies.

The log-redaction test uses a known-rare substring in the request text and
asserts it does not appear in any captured log record. The no-persistence
test watches the repo tree before/after a request and asserts no new paths
appeared outside explicit temp roots.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path


# A string we would never type unprompted into a log: if it leaks, we see it.
CANARY = "CANARY-5cf3e-DO-NOT-LOG"


def test_request_body_is_not_logged(app_client, caplog):
    with caplog.at_level(logging.DEBUG):
        resp = app_client.post("/api/analyze", json={"text": f"sugar {CANARY}"})
    assert resp.status_code == 200
    joined = "\n".join(
        [record.getMessage() for record in caplog.records]
        + [str(record.args) for record in caplog.records if record.args]
    )
    assert CANARY not in joined, (
        f"request body leaked into logs: {joined}"
    )


def _snapshot_tree(root: Path) -> set[Path]:
    out: set[Path] = set()
    for p in root.rglob("*"):
        parts = p.parts
        # Skip volatile areas the test cannot control.
        if any(seg in {"__pycache__", ".pytest_cache", "node_modules", ".venv"} for seg in parts):
            continue
        out.add(p)
    return out


def test_no_files_created_under_repo_during_request(app_client):
    repo_root = Path(__file__).resolve().parents[3]
    before = _snapshot_tree(repo_root)
    resp = app_client.post("/api/analyze", json={"text": "sugar, palm oil"})
    assert resp.status_code == 200
    after = _snapshot_tree(repo_root)
    created = sorted(after - before)
    # Allow the telemetry sidecar file if someone has telemetry on locally:
    # the web API never touches it, but the engine import could, so filter.
    created = [p for p in created if "telemetry" not in p.name.lower()]
    assert created == [], f"unexpected paths created during a request: {created}"


def test_environment_variables_are_not_mutated(app_client):
    before = dict(os.environ)
    resp = app_client.post("/api/analyze", json={"text": "sugar"})
    after = dict(os.environ)
    assert resp.status_code == 200
    assert before == after
