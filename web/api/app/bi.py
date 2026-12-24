"""`GET /api/bi/{view}` and `GET /api/bi/manifest` — serve the sanitized
snapshot files that `tools/bi_snapshot.py` commits to
`web/api/app/snapshots/`.

Design notes
------------
* Views are fetched by name from a fixed allow-list — never by raw path
  segments — so a request like `/api/bi/../../etc/passwd` is rejected at
  the router level.
* ETags are strong, derived from a SHA-256 over the file contents. Clients
  sending `If-None-Match` get a `304 Not Modified` with no body.
* Snapshots are considered immutable per generation: `Cache-Control` is
  set to a long max-age and `public`, so a CDN or shared cache can
  reuse them across users. Re-running `tools/bi_snapshot.py` produces a
  different ETag and busts the cache.
* No rate limit here — the BI endpoint serves static bytes and is cheap.
  The rate limit is only applied to `/api/analyze`, which is the
  expensive, stateful entry point.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, Response

router = APIRouter(prefix="/api/bi")

# Must match tools/bi_snapshot.py BI_VIEWS. Re-declared here (not imported)
# because `tools/` is not an installable package.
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

MANIFEST_NAME = "manifest.json"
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


@router.get("/manifest")
def get_manifest(request: Request) -> Response:
    snapshots_dir: Path = request.app.state.config.snapshots_dir
    return _serve_json_file(snapshots_dir / MANIFEST_NAME, request)


@router.get("/{view}")
def get_view(view: str, request: Request) -> Response:
    if view not in SNAPSHOT_VIEWS:
        raise HTTPException(status_code=404, detail="unknown view")
    snapshots_dir: Path = request.app.state.config.snapshots_dir
    return _serve_json_file(snapshots_dir / f"{view}.json", request)
