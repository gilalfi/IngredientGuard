"""Data pipeline helpers (Bronze -> Silver -> Gold).

Modules here are only exercised by the scheduled `data-pipeline.yml`
workflow and the `tools/` scripts that back it. The engine's import
tree stays stdlib-only — nothing here is loaded at analysis time.
"""
