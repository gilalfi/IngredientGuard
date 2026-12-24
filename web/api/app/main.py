"""FastAPI application factory.

`create_app()` can be called from tests (with a synthetic `WebConfig`) or
from a production server (defaults from env vars). The dataset is loaded
once in `lifespan.startup`; subsequent requests read from `app.state.store`
so there is **no per-request engine spawn and no per-request disk I/O**.

The app is intentionally minimal for W3:
  * routes: `GET /healthz`, `POST /api/analyze`;
  * one middleware: body-size guard (returns 413 before the body is read);
  * no OpenAPI/docs surface (closed by default — opened explicitly if we
    want it later);
  * no logging of request bodies anywhere.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator, Awaitable, Callable

from fastapi import FastAPI
from fastapi.responses import JSONResponse
from starlette.requests import Request
from starlette.responses import Response

from ingredientguard import ENGINE_NAME, __version__
from ingredientguard.store import DatasetStore

from .analyze import router as analyze_router
from .config import WebConfig, load_config


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    config: WebConfig = app.state.config
    # Loaded exactly once per worker. Pin by `test_dataset_loaded_once_*`.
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
    _install_body_size_guard(app, cfg.max_request_bytes)
    app.include_router(analyze_router)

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
