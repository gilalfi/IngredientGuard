"""IngredientGuard Web API: thin FastAPI wrapper around the engine (ADR-0001).

The API never persists anything, never logs request bodies, and loads the
dataset exactly once per worker in `lifespan`. See `main.create_app` and
`analyze.router` for details; see `docs/telemetry.md` for the separate
local-only telemetry story.
"""
