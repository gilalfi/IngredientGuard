"""FastAPI application factory.

`create_app()` can be called from tests (with a synthetic `WebConfig`) or
from a production server (defaults from env vars). The dataset is loaded
once in `lifespan.startup`; subsequent requests read from `app.state.store`
so there is **no per-request engine spawn and no per-request disk I/O**.

Layers installed on top of the W3 MVP:
  * body-size guard (413 before the body is read)                [W3]
  * per-IP rate limit via slowapi                                 [W4]
  * `Cache-Control: no-store` + `X-Content-Type-Options`          [W4]
  * `GET /api/bi/{view}` with ETag / 304                           [W4]
  * CORS with a strict allow-list driven by config                 [W9]
  * HSTS + CSP + Permissions-Policy on /api/*                      [W9]
  * structured JSON access log + `/readyz` observability           [W10]
"""
from __future__ import annotations

import time
from contextlib import asynccontextmanager
from typing import AsyncIterator, Awaitable, Callable

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from starlette.requests import Request
from starlette.responses import Response

from ingredientguard import ENGINE_NAME, __version__
from ingredientguard.store import DatasetStore

from .analyze import router as analyze_router
from .bi import router as bi_router
from .config import WebConfig, load_config
from .limiter import limiter, set_rate_limit
from .logging_conf import configure_logging, install_access_log

# Content-Security-Policy for /api/* responses. Everything the API serves
# is JSON — no HTML, no inline scripts — so the policy is extremely
# restrictive. `default-src 'none'` blocks any attempt to load additional
# resources from an API response. frame-ancestors keeps the API out of
# iframes entirely.
_CSP = (
    "default-src 'none'; "
    "frame-ancestors 'none'; "
    "base-uri 'none'; "
    "form-action 'none'"
)

_PERMISSIONS_POLICY = (
    "accelerometer=(), camera=(), geolocation=(), gyroscope=(), "
    "magnetometer=(), microphone=(), payment=(), usb=()"
)

_HSTS = "max-age=31536000; includeSubDomains"


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    config: WebConfig = app.state.config
    app.state.boot_at_monotonic = time.monotonic()
    app.state.store = DatasetStore.load(config.dataset_path)
    app.state.ready = True
    yield
    app.state.ready = False
    # Nothing to tear down — DatasetStore is in-memory, no connections.


def _install_body_size_guard(app: FastAPI, max_bytes: int) -> None:
    @app.middleware("http")
    async def body_size(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        cl = request.headers.get("content-length")
        if cl is not None:
            try:
                size = int(cl)
            except ValueError:
                size = -1
            if size > max_bytes:
                return JSONResponse(
                    {"detail": f"request body exceeds {max_bytes} bytes"},
                    status_code=413,
                )
        return await call_next(request)


def _install_security_headers(app: FastAPI, csp_mode: str) -> None:
    csp_header = (
        "Content-Security-Policy-Report-Only" if csp_mode == "report-only" else "Content-Security-Policy"
    )

    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        path = request.url.path
        if path.startswith("/api/"):
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("Referrer-Policy", "no-referrer")
            response.headers.setdefault("Permissions-Policy", _PERMISSIONS_POLICY)
            response.headers.setdefault(csp_header, _CSP)
            # HSTS is only meaningful over HTTPS. Fly.io terminates TLS
            # upstream and forwards `X-Forwarded-Proto`; `--proxy-headers`
            # on uvicorn surfaces it. Emit HSTS when the request was HTTPS.
            if request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https":
                response.headers.setdefault("Strict-Transport-Security", _HSTS)
            if path == "/api/analyze":
                response.headers["Cache-Control"] = "no-store"
        return response


def _install_cors(app: FastAPI, allowed_origins: tuple[str, ...]) -> None:
    if not allowed_origins:
        # No browser Origin is allowed; curl + server-to-server still work.
        # Preflight requests from any Origin will be denied with no ACAO.
        return
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(allowed_origins),
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["Content-Type", "If-None-Match", "Accept"],
        allow_credentials=False,
        max_age=600,
        expose_headers=["ETag", "X-RateLimit-Limit", "X-RateLimit-Remaining", "Retry-After"],
    )


def create_app(config: WebConfig | None = None) -> FastAPI:
    cfg = config or load_config()
    configure_logging()
    app = FastAPI(
        title="IngredientGuard Web API",
        version=__version__,
        lifespan=_lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.config = cfg
    app.state.ready = False
    app.state.boot_at_monotonic = time.monotonic()
    set_rate_limit(cfg.rate_limit)

    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    # Middleware install order matters: last-added runs first. The access
    # log wraps everything so it sees the final status code. CORS must
    # still run before security-header middleware so its OPTIONS short-
    # circuit inherits the hardening from the outer wrapper.
    _install_body_size_guard(app, cfg.max_request_bytes)
    _install_security_headers(app, cfg.csp_mode)
    _install_cors(app, cfg.allowed_origins)
    install_access_log(app)

    app.include_router(analyze_router)
    app.include_router(bi_router)

    @app.get("/healthz")
    def healthz() -> dict:
        store = getattr(app.state, "store", None)
        dataset_version = getattr(store, "version", None) if store is not None else None
        boot = getattr(app.state, "boot_at_monotonic", time.monotonic())
        return {
            "status": "ok",
            "engine": ENGINE_NAME,
            "engine_version": __version__,
            "dataset_version": dataset_version,
            "uptime_seconds": int(time.monotonic() - boot),
        }

    @app.get("/readyz")
    def readyz() -> Response:
        """Shallow readiness: fails until lifespan.startup has loaded the
        dataset. Separate from /healthz so a load balancer can tell apart
        'alive but still booting' from 'alive and ready to serve'."""
        ready = getattr(app.state, "ready", False)
        if not ready:
            return JSONResponse({"status": "starting"}, status_code=503)
        return JSONResponse({"status": "ready"}, status_code=200)

    return app
