# Deployment

ADR-0001 PR W9. Splits the public surface across two providers:

| Surface | Host | What it serves |
|---|---|---|
| **API** (`web/api/`) | Fly.io | `POST /api/analyze`, `GET /api/bi/{view}`, `GET /healthz`. Stateless. |
| **App** (`web/app/`) | Cloudflare Pages | SvelteKit static shell. All JS/CSS served from the edge. |

Target domains (replace with your own in `wrangler.toml`, `fly.toml`, and the dashboards):

| Role | Domain |
|---|---|
| Web app | `ingredientguard.app` (apex + `www`) |
| API | `api.ingredientguard.app` |

`extension/` is untouched by this plan — the VS Code extension and the
engine continue to ship via the existing `.vsix` path.

---

## No secrets in the repo

Three rules the pre-push audit enforces, and that the `.gitignore`
already reflects:

1. **`.env` files are ignored.** Each surface has a `.env.example`
   committed — real values live locally or in the host's secret store.
2. **`fly.toml` and `wrangler.toml` are committed** because they
   declare *infrastructure shape*, not secrets. The `[env]` / `[vars]`
   blocks only hold public config (rate-limit string, dataset path).
3. **Runtime secrets** (LLM API key, CORS allow-list beyond the public
   defaults) are set via `flyctl secrets set …` and the Cloudflare
   Pages dashboard respectively.

---

## Web API — Fly.io

### One-time setup

```bash
# From the repo root (Dockerfile COPYs from pipeline/ + web/api/).
flyctl apps create ingredientguard-api
flyctl ips allocate-v4 --app ingredientguard-api
flyctl ips allocate-v6 --app ingredientguard-api

# Point DNS at Fly's anycast addresses (one A, one AAAA). After DNS
# propagates, request the TLS cert:
flyctl certs add api.ingredientguard.app --app ingredientguard-api
```

### Secrets

Set once in the Fly dashboard or with `flyctl`:

```bash
# Allow-list for CORS preflight. Comma-separated; include staging + prod.
flyctl secrets set \
  INGREDIENTGUARD_WEB_ORIGINS="https://ingredientguard.app,https://www.ingredientguard.app" \
  --app ingredientguard-api

# Optional: tighten the rate limit (default is 60/minute).
flyctl secrets set INGREDIENTGUARD_WEB_RATE_LIMIT="30/minute" --app ingredientguard-api
```

### Deploy

```bash
flyctl deploy --app ingredientguard-api
```

### Health + rollback

- Fly's HTTP check hits `/healthz` every 15 s with a 10 s grace window
  (`fly.toml`).
- `/healthz` returns `{engine, engine_version, dataset_version}` — a
  deploy that broke the dataset load will fail health immediately.
- Rollback: `flyctl releases list` → `flyctl deploy --image <prev>`.

### Production invariants (pinned by tests)

| Check | File |
|---|---|
| `/api/analyze` returns `Cache-Control: no-store` and never logs the body | `tests/test_no_persistence.py`, `tests/test_security_headers.py` |
| CSP `default-src 'none'; frame-ancestors 'none'` on every `/api/*` response | `tests/test_production_hardening.py` |
| Permissions-Policy denies camera / geolocation / microphone / etc. | `tests/test_production_hardening.py` |
| HSTS emitted when `X-Forwarded-Proto: https` (Fly terminates TLS) | `tests/test_production_hardening.py` |
| CORS: unknown Origin denied, allow-listed Origin passes preflight | `tests/test_production_hardening.py` |
| Rate-limit exposes `X-RateLimit-*` + `Retry-After` on 429 | `tests/test_rate_limit.py` |

---

## Web App — Cloudflare Pages

### One-time setup

In the Cloudflare dashboard → **Pages → Create a project → Connect to Git**:

| Field | Value |
|---|---|
| Framework preset | **SvelteKit** (or none; the build command does the work) |
| Build command | `cd web/app && npm ci && npm run build` |
| Build output directory | `web/app/build` |
| Root directory | `/` |
| Node version | `22` (set via `NODE_VERSION` env var) |

Then **Settings → Environment variables → Production**:

| Name | Value |
|---|---|
| `VITE_API_BASE` | `https://api.ingredientguard.app` |
| `NODE_VERSION` | `22` |

### Custom domain + HTTPS

1. **Pages → Custom domains → Set up a custom domain** → `ingredientguard.app`.
2. Cloudflare auto-provisions a Universal SSL cert (90-day rolling).
3. Add a redirect rule `www.ingredientguard.app` → `ingredientguard.app`.

### Headers + redirects

- `web/app/static/_headers` is checked in and applied at the edge. It
  sets CSP (incl. `connect-src https://api.ingredientguard.app`),
  nosniff, Referrer-Policy, Permissions-Policy, HSTS, COOP, CORP, and
  per-path `Cache-Control` for the service worker (`max-age=0`) vs
  SvelteKit immutable assets (`max-age=31536000, immutable`).
- `web/app/static/_redirects` rewrites `/dashboard/*` to `/index.html`
  (SPA fallback for the client-fetched dashboard route).

Edit those files; `wrangler pages deploy` ships them with the build.

### Deploy from CI

The `web-app-ci.yml` workflow already produces a build on every PR.
Optional CD: add a Cloudflare Pages build hook URL as a GitHub Actions
secret and curl it on push to `main`. Out of scope for this PR.

### Production invariants (pinned by tests)

| Check | File |
|---|---|
| Build-output gzipped JS total < 150 kB | `web/app/scripts/check-build-budget.mjs` |
| Lighthouse Performance ≥ 0.90 and Accessibility ≥ 0.95 | `web/app/lighthouserc.cjs` |
| PWA manifest icons all resolve to a real file | `tests/unit/manifest_icons.test.ts` |
| Service worker never caches non-2xx responses | `tests/unit/sw_cache_rules.test.ts` |
| Hebrew locale table pulled from the pipeline source of truth | `tests/unit/locale_sync.test.ts` |

---

## DNS summary

```
ingredientguard.app         CNAME   <project>.pages.dev        (Cloudflare proxied)
www.ingredientguard.app     CNAME   ingredientguard.app         (redirect rule)
api.ingredientguard.app     A       66.241.125.*                (Fly IPv4)
api.ingredientguard.app     AAAA    2a09:8280:1::*              (Fly IPv6)
```

Exact IPs come from `flyctl ips list --app ingredientguard-api` after
`ips allocate`.

---

## Smoke-test playbook

After a fresh deploy:

```bash
# API health
curl -sSf https://api.ingredientguard.app/healthz | jq .

# CORS preflight from the app's origin
curl -sSI https://api.ingredientguard.app/api/analyze \
  -H 'Origin: https://ingredientguard.app' \
  -H 'Access-Control-Request-Method: POST' \
  -H 'Access-Control-Request-Headers: content-type' \
  -X OPTIONS | grep -i access-control

# Analyze round-trip
curl -sSf https://api.ingredientguard.app/api/analyze \
  -H 'Content-Type: application/json' \
  -d '{"text":"sugar, palm oil, salt"}' | jq '{score,grade}'

# BI endpoint (returns 404 until bi_snapshot.py commits a snapshot)
curl -sSI https://api.ingredientguard.app/api/bi/manifest | head -1

# App
curl -sSI https://ingredientguard.app/ | grep -Ei 'content-security-policy|strict-transport-security'
```

If anything above returns a non-2xx or the wrong header, the step is
reproducible locally — the same assertions run in CI against a
hermetic `TestClient` (API) and `vitest`/LHCI (App).
