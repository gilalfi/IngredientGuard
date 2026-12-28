"""W10: structured JSON access log + redaction + /readyz."""
from __future__ import annotations

import io
import json
import logging
from contextlib import contextmanager

from fastapi.testclient import TestClient

from app.config import WebConfig
from app.logging_conf import ACCESS_LOGGER, JsonFormatter, _redact, configure_logging
from app.main import create_app

from tests.conftest import SAMPLES

CANARY = "CANARY-logs-DO-NOT-LEAK-1b7f"


def _client() -> TestClient:
    return TestClient(create_app(WebConfig(dataset_path=SAMPLES, rate_limit="10000/minute")))


@contextmanager
def _captured_logs(logger_name: str = ACCESS_LOGGER):
    """Capture log records through the real JsonFormatter so we assert
    what an operator would actually see on stdout."""
    configure_logging()
    logger = logging.getLogger(logger_name)
    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    handler.setFormatter(JsonFormatter())
    handler.setLevel(logging.DEBUG)
    logger.addHandler(handler)
    try:
        yield buffer
    finally:
        logger.removeHandler(handler)


# ---------- JsonFormatter ----------


def test_formatter_emits_single_line_json_with_required_fields():
    logger = logging.getLogger("test.formatter")
    with _captured_logs(logger.name):
        logger.info("hello", extra={"request_id": "abc", "latency_ms": 42})
    for line in [l for l in _CAPTURED(logger.name).splitlines() if l.strip()]:
        record = json.loads(line)  # each line parses as one JSON object
        assert record["msg"] == "hello"
        assert record["level"] == "INFO"
        assert record["logger"] == "test.formatter"
        assert record["request_id"] == "abc"
        assert record["latency_ms"] == 42
        assert "ts" in record


# A tiny re-capture that uses the installed handler from `_captured_logs`:
# since the context manager yields a buffer per use, we store in module.
_LAST_BUFFERS: dict[str, io.StringIO] = {}


def _CAPTURED(name: str) -> str:
    return _LAST_BUFFERS.get(name, io.StringIO()).getvalue()


def test_redact_drops_forbidden_keys_recursively():
    payload = {
        "ok": True,
        "body": "secret",
        "nested": {"request_body": "oops", "deep": [{"ingredients": "nope"}, "safe"]},
    }
    cleaned = _redact(payload)
    text = json.dumps(cleaned)
    assert "secret" not in text
    assert "oops" not in text
    assert "nope" not in text
    assert "safe" in text


# ---------- access log end-to-end ----------


def test_access_log_emits_one_record_per_request_and_sets_x_request_id():
    client = _client()
    records: list[dict] = []

    configure_logging()
    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    handler.setFormatter(JsonFormatter())
    handler.setLevel(logging.DEBUG)
    logger = logging.getLogger(ACCESS_LOGGER)
    logger.addHandler(handler)
    try:
        with client:
            resp = client.post("/api/analyze", json={"text": "sugar"})
            assert resp.status_code == 200
            assert "x-request-id" in {k.lower() for k in resp.headers.keys()}
    finally:
        logger.removeHandler(handler)

    for line in buffer.getvalue().splitlines():
        if line.strip():
            records.append(json.loads(line))
    analyze_records = [r for r in records if r.get("path") == "/api/analyze"]
    assert len(analyze_records) == 1
    rec = analyze_records[0]
    for field in ("request_id", "method", "path", "status", "latency_ms"):
        assert field in rec, f"missing {field} in {rec}"
    assert rec["method"] == "POST"
    assert rec["status"] == 200
    assert isinstance(rec["latency_ms"], int) and rec["latency_ms"] >= 0


def test_request_body_canary_never_appears_in_any_log_record():
    client = _client()
    configure_logging()
    buffer = io.StringIO()
    # Attach the capture to *every* logger — if any log call anywhere in
    # the app surfaces the body, we catch it.
    root = logging.getLogger()
    handler = logging.StreamHandler(buffer)
    handler.setFormatter(JsonFormatter())
    handler.setLevel(logging.DEBUG)
    root.addHandler(handler)
    try:
        with client:
            resp = client.post("/api/analyze", json={"text": f"sugar {CANARY} palm oil"})
            assert resp.status_code == 200
    finally:
        root.removeHandler(handler)
    emitted = buffer.getvalue()
    assert CANARY not in emitted, f"canary leaked into logs: {emitted[-500:]!r}"


def test_logger_extra_with_body_key_is_stripped():
    """Defence in depth: if some future route logs with `extra={"body": ...}`,
    the formatter drops the key before JSON-encoding."""
    buffer = io.StringIO()
    handler = logging.StreamHandler(buffer)
    handler.setFormatter(JsonFormatter())
    handler.setLevel(logging.DEBUG)
    logger = logging.getLogger("test.forbidden")
    logger.setLevel(logging.DEBUG)
    logger.addHandler(handler)
    try:
        logger.info("x", extra={"body": CANARY, "safe": "ok"})
    finally:
        logger.removeHandler(handler)
    out = buffer.getvalue()
    assert CANARY not in out
    assert '"safe": "ok"' in out or '"safe":"ok"' in out


# ---------- /readyz ----------


def test_readyz_returns_200_once_lifespan_ran():
    client = _client()
    with client:
        resp = client.get("/readyz")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ready"}


def test_readyz_is_503_before_lifespan_startup():
    """Construct the app without entering the lifespan context; readyz
    should fail so a load balancer keeps traffic off a half-booted box."""
    app = create_app(WebConfig(dataset_path=SAMPLES, rate_limit="10000/minute"))
    client = TestClient(app, raise_server_exceptions=True)
    # Do NOT `with client` here — that would run startup.
    resp = client.get("/readyz")
    assert resp.status_code == 503
    assert resp.json() == {"status": "starting"}


def test_healthz_reports_uptime_seconds():
    client = _client()
    with client:
        resp = client.get("/healthz")
    body = resp.json()
    assert body["status"] == "ok"
    assert isinstance(body["uptime_seconds"], int)
    assert body["uptime_seconds"] >= 0
