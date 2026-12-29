"""`GET /api/bi/*` endpoints — serve the sanitized snapshot files
committed to `web/api/app/snapshots/` (user telemetry) and
`web/api/app/snapshots/market/` (public-catalogue Market BI).

Design notes
------------
* Views are fetched by name from fixed allow-lists — never by raw
  path segments — so `/api/bi/../../etc/passwd` is rejected at the
  router level. The `market/` tree sits under a dedicated route
  prefix with its own allow-list.
* ETags are strong, derived from a SHA-256 over the file contents.
  `If-None-Match` matches return `304 Not Modified` with no body.
* Snapshots are considered immutable per generation: `Cache-Control`
  is set to a long max-age and `public`, so a CDN or shared cache can
  reuse them across users. Re-running the snapshot tool produces a
  different ETag and busts the cache.
* No rate limit here — the BI endpoint serves static bytes and is
  cheap. The rate limit is only applied to `/api/analyze`.
* **No raw ingredient text** appears in any served payload — the
  snapshot tooling (`tools/bi_snapshot.py`,
  `tools/seed_public_snapshots.py`) is responsible for redaction;
  this layer only serves what the tools wrote.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response

router = APIRouter(prefix="/api/bi")

# Data Observability views (user-telemetry, strict redaction).
# Must match tools/bi_snapshot.py BI_VIEWS. Re-declared here (not
# imported) because `tools/` is not an installable package.
SNAPSHOT_VIEWS = frozenset(
    {
        "v_bi_operational",
        "v_bi_coverage",
        "v_bi_unmatched_hotlist",
        "v_bi_lineage_flow",
        "v_bi_score_components",
        "v_bi_dataset_quality",
    }
)

# Market BI views (public-catalogue). Backed by
# tools/seed_public_snapshots.py; same ETag + redaction pipeline.
MARKET_VIEWS = frozenset(
    {
        "market_category_summary",
        "market_top_offenders",
    }
)

MANIFEST_NAME = "manifest.json"
MARKET_SUBDIR = "market"
CACHE_MAX_AGE_SECONDS = 3600


def _etag_for(path: Path) -> str:
    """Strong ETag: `"<sha256>"`. SHA-256 of the file bytes is overkill for
    cache validation but trivial to compute and future-proof."""
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return f'"{digest}"'


def _serve_json_file(path: Path, request: Request) -> Response:
    if not path.is_file():
        raise HTTPException(status_code=404, detail="snapshot not found")
    etag = _etag_for(path)
    if request.headers.get("if-none-match") == etag:
        return Response(
            status_code=304,
            headers={"ETag": etag, "Cache-Control": f"public, max-age={CACHE_MAX_AGE_SECONDS}"},
        )
    response = FileResponse(path, media_type="application/json")
    response.headers["ETag"] = etag
    response.headers["Cache-Control"] = f"public, max-age={CACHE_MAX_AGE_SECONDS}"
    return response


# --------------------------------------------------- Data Observability (default)


@router.get("/manifest")
def get_manifest(request: Request) -> Response:
    snapshots_dir: Path = request.app.state.config.snapshots_dir
    return _serve_json_file(snapshots_dir / MANIFEST_NAME, request)


# --------------------------------------------------- Market BI (public-catalogue)
#
# `market/manifest` must be declared *before* the catch-all `/{view}`
# route below so FastAPI prefers it over the dynamic param match.


@router.get("/market/manifest")
def get_market_manifest(request: Request) -> Response:
    snapshots_dir: Path = request.app.state.config.snapshots_dir
    return _serve_json_file(snapshots_dir / MARKET_SUBDIR / MANIFEST_NAME, request)


@router.get("/market/{view}")
def get_market_view(view: str, request: Request) -> Response:
    if view not in MARKET_VIEWS:
        raise HTTPException(status_code=404, detail="unknown market view")
    snapshots_dir: Path = request.app.state.config.snapshots_dir
    return _serve_json_file(snapshots_dir / MARKET_SUBDIR / f"{view}.json", request)


# --------------------------------------------------- Data Observability views
# (declared last so `market/*` wins the path match.)


@router.get("/{view}")
def get_view(view: str, request: Request) -> Response:
    if view not in SNAPSHOT_VIEWS:
        raise HTTPException(status_code=404, detail="unknown view")
    snapshots_dir: Path = request.app.state.config.snapshots_dir
    return _serve_json_file(snapshots_dir / f"{view}.json", request)
