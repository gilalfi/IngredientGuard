# IngredientGuard Web

Scaffold for the public web/PWA layer described in
[ADR-0001](../docs/adr-0001-web-pwa.md) *(ADR still lives in chat; land it with PR W1.5)*.

Nothing here runs yet — runtime code lands in later PRs:

| Dir | PR | Contents |
|---|---|---|
| `web/api/` | **W3+** | FastAPI wrapper over the deterministic engine; stateless `POST /api/analyze`; `GET /api/bi/*` serving the committed snapshots in `web/api/app/snapshots/`. |
| `web/app/` | **W5+** | SvelteKit PWA. English + Hebrew (RTL), installable, offline app-shell. |

## Snapshots

`tools/bi_snapshot.py` (shipped in PR W2) reads a local `telemetry.sqlite` and
writes sanitized `v_bi_*.json` files into `web/api/app/snapshots/`, suitable
for check-in. The snapshot pipeline **never** emits `raw_text` or
`normalized_text`, and applies an `occurrences >= 5` k-anonymity floor on the
unmatched hotlist.

## Hard rules baked into CI

* `pipeline/` may never import `web.*`. Enforced by
  [`tools/import_graph_check.py`](../tools/import_graph_check.py) in the
  main `ci.yml` and the web-specific workflows.
* `extension/` is untouched by any web/ PR in the ADR rollout.
