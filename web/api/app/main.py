"""FastAPI application factory.

`create_app()` can be called from tests (with a synthetic `WebConfig`) or
from a production server (defaults from env vars). The dataset is loaded
once in `lifespan.startup`; subsequent requests read from `app.state.store`
so there is **no per-request engine spawn and no per-request disk I/O**.

W4 adds three safety layers on top of the W3 MVP:
  * per-IP rate limit via slowapi (default `60/minute`, override through
    `WebConfig.rate_limit`);
  * `Cache-Control: no-store` on `/api/analyze` and
    `X-Content-Type-Options: nosniff` on everything under `/api/`;
  * a committed-snapshot surface at `GET /api/bi/{view}` with ETag/304
    (see `app.bi`).
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator, Awaitable, Callable

from fastapi import FastAPI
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


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    config: WebConfig = app.state.config
    app.state.store = DatasetStore.load(config.dataset_path)
    yield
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


def _install_security_headers(app: FastAPI) -> None:
    @app.middleware("http")
    async def security_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("Referrer-Policy", "no-referrer")
            # /api/analyze is non-cacheable; /api/bi/ sets its own cache
            # headers (overrides this setdefault).
            if request.url.path == "/api/analyze":
                response.headers["Cache-Control"] = "no-store"
        return response


def create_app(config: WebConfig | None = None) -> FastAPI:
    cfg = config or load_config()
    app = FastAPI(
        title="IngredientGuard Web API",
        version=__version__,
        lifespan=_lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.config = cfg
    set_rate_limit(cfg.rate_limit)

    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    _install_body_size_guard(app, cfg.max_request_bytes)
    _install_security_headers(app)

    app.include_router(analyze_router)
    app.include_router(bi_router)

    @app.get("/healthz")
    def healthz() -> dict:
        store = getattr(app.state, "store", None)
        dataset_version = getattr(store, "version", None) if store is not None else None
        return {
            "status": "ok",
            "engine": ENGINE_NAME,
            "engine_version": __version__,
            "dataset_version": dataset_version,
        }

    return app
