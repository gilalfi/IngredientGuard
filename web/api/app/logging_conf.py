"""Structured JSON logging for the Web API.

Design:
  * One log record per HTTP request, emitted after the response ships.
  * Fields are **explicitly** enumerated — never `request.body`,
    never full headers, never cookies. A `CANARY` test in
    `test_structured_logging.py` fails if a request body substring
    ever reaches a formatted record, catching accidental additions.
  * The formatter is a pure `logging.Formatter` subclass that emits
    newline-delimited JSON. Any extras set via `logger.info(..., extra={})`
    are merged, so a route handler can attach `report_fingerprint`
    without the framework caring.

This file is Vitest-irrelevant and extension/pipeline-irrelevant — it
stays scoped to `web/api/app/`.
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable

from fastapi import FastAPI
from starlette.requests import Request
from starlette.responses import Response

ACCESS_LOGGER = "ingredientguard.access"
APP_LOGGER = "ingredientguard.app"

# Fields that must *never* appear in a record. These are stripped from
# `extra` dicts defensively before the JSON formatter sees them.
_FORBIDDEN_KEYS = frozenset(
    {
        "body",
        "request_body",
        "text",
        "payload",
        "ingredients",
        "content",
        "cookies",
        "authorization",
        "api_key",
    }
)

# Stdlib LogRecord has a fixed set of attributes we want to flatten; the
# rest become `extras`. Keep in sync with Python docs.
_STD_RECORD_ATTRS = frozenset(
    {
        "name", "msg", "args", "levelname", "levelno", "pathname",
        "filename", "module", "exc_info", "exc_text", "stack_info",
        "lineno", "funcName", "created", "msecs", "relativeCreated",
        "thread", "threadName", "processName", "process", "message",
        "asctime", "taskName",
    }
)


class JsonFormatter(logging.Formatter):
    """Emit one JSON object per record on a single line.

    Standard fields: `ts`, `level`, `logger`, `msg`. Any `extra` passed
    to the log call is merged in after forbidden keys are stripped.
    Exception info is appended as `exc` (stringified; stack traces are
    useful but the body-leak test still catches canaries inside them).
    """

    def format(self, record: logging.LogRecord) -> str:  # type: ignore[override]
        # `time.strftime` doesn't accept `%f`; build the millisecond
        # suffix manually from the record's `msecs` so the timestamp
        # survives both Python 3.10 and 3.12.
        iso = datetime.fromtimestamp(record.created, tz=timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S"
        )
        ts = f"{iso}.{int(record.msecs):03d}Z"
        out: dict[str, Any] = {
            "ts": ts,
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key, value in record.__dict__.items():
            if key in _STD_RECORD_ATTRS or key in _FORBIDDEN_KEYS:
                continue
            if key.startswith("_"):
                continue
            out[key] = _redact(value)
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out, ensure_ascii=False, default=str)


def _redact(value: Any) -> Any:
    """Recursively drop forbidden keys from dict/list payloads. Keeps a
    log call like `logger.info("x", extra={"meta": {"body": ...}})`
    from leaking the body through a nested dict."""
    if isinstance(value, dict):
        return {k: _redact(v) for k, v in value.items() if k not in _FORBIDDEN_KEYS}
    if isinstance(value, (list, tuple)):
        return [_redact(v) for v in value]
    return value


def configure_logging(level: int = logging.INFO) -> None:
    """Install the JSON formatter on the root + our named loggers.

    Idempotent — safe to call in tests, reload loops, etc."""
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    handler.setLevel(level)
    # Deduplicate: if configure_logging was already called, don't keep
    # stacking handlers.
    for name in (None, ACCESS_LOGGER, APP_LOGGER):
        logger = logging.getLogger(name) if name else logging.getLogger()
        logger.setLevel(level)
        for existing in list(logger.handlers):
            if getattr(existing, "_ingredientguard_json", False):
                logger.removeHandler(existing)
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        handler.setLevel(level)
        handler._ingredientguard_json = True  # type: ignore[attr-defined]
        logger.addHandler(handler)


def install_access_log(app: FastAPI) -> None:
    """Middleware that emits one structured record per request.

    Never logs the body. `request_id` is a fresh ULID-ish token the
    response surfaces back as an `X-Request-Id` header so an operator
    can correlate a user report with a log line.
    """
    logger = logging.getLogger(ACCESS_LOGGER)

    @app.middleware("http")
    async def access_log(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = uuid.uuid4().hex
        start = time.perf_counter()
        status = 0
        try:
            response = await call_next(request)
            status = response.status_code
        except Exception:
            # Log and re-raise so the framework can still 500 cleanly.
            latency_ms = int((time.perf_counter() - start) * 1000)
            logger.exception(
                "request failed",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "latency_ms": latency_ms,
                    "status": 500,
                },
            )
            raise
        latency_ms = int((time.perf_counter() - start) * 1000)
        response.headers.setdefault("X-Request-Id", request_id)
        logger.info(
            "request",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": request.url.path,
                "status": status,
                "latency_ms": latency_ms,
                # No remote address — the behind-a-proxy IP is already
                # in slowapi's bucket key; logging it again is a PII
                # risk and buys nothing.
            },
        )
        return response
