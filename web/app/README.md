# IngredientGuard Web App

SvelteKit PWA shell (ADR-0001, PRs W5–W8). English + Hebrew (RTL)
layout, locale switcher, live analyze flow against the Python API, a
`/dashboard` route consuming the committed `/api/bi/*` snapshots,
offline-safe caching + installable PWA manifest, local "Recent" history
in IndexedDB, and a build-time sync that pulls Hebrew ingredient terms
from the pipeline so the frontend never maintains its own copy.

What this ships
---------------

* SvelteKit 2 + Svelte 5 scaffold, static adapter (Cloudflare Pages friendly).
* Locale switcher (`<html dir>` / `<html lang>` sync, no FOUC in prod).
* `$lib/api/analyze.ts` — fetch wrapper for `POST /api/analyze`, with
  abort + timeout; `VITE_API_BASE` picks the backend URL.
* `$lib/components/Report.svelte` — renders grade/score, alerts,
  score breakdown, and ingredient lineage from the engine's report JSON.
  No scoring logic lives here.
* `$lib/charts/{LineChart,BarChart}.svelte` + `scale.ts` — inline-SVG
  primitives (no external chart library) shared by `/dashboard`. Same
  shape as `tools/bi_dashboard.py`'s panels.
* `/dashboard` — fetches `/api/bi/manifest` + each `v_bi_*` on mount;
  renders six panels. Shows a per-panel "snapshot unavailable" banner on
  404 and a manifest banner surfacing the k-anonymity floor and
  redacted columns the Python snapshot tool enforced.
* **PWA (W8)**: `static/icons/{icon,apple-touch-icon}.svg`,
  `static/manifest.webmanifest` with maskable+any icons, theme/background
  colours, and `apple-touch-icon` / `theme-color` meta tags in
  `app.html`.
* **Service worker (W8)**: `src/service-worker.ts` + pure cache rules in
  `$lib/sw/cacheRules.ts`. Shell cache keyed on the SvelteKit build
  version; non-2xx responses **never** enter the cache; `/api/analyze`
  is network-only with an offline-fallback JSON response that the
  existing `AnalyzeFailure` path handles; `/api/bi/*` is cache-first
  with background revalidation (snapshots are immutable per generation).
* **Local history (W8)**: `$lib/history/db.ts` stores the last 20
  analyses in IndexedDB keyed by `report_fingerprint`. "Recent" list
  under the form opens a prior report with one click; "Clear" wipes the
  store. Nothing ever leaves the browser.
* `scripts/sync-locale-tables.mjs` — build-time copy from
  `pipeline/ingredientguard/locale_tables/`. Destination is gitignored.
* `scripts/check-build-budget.mjs` — fails `npm run build` when total
  gzipped JS exceeds 150 kB.
* **Lighthouse CI (W8)** — `lighthouserc.cjs` asserts Performance ≥ 90
  and Accessibility ≥ 95 on the built shell; Best-Practices and PWA are
  tracked as warnings until W9 serves it over HTTPS.
* Vitest unit tests: i18n, RTL, analyze client (fetch mocked), Report
  component, SW cache rules, IndexedDB history store (via
  `fake-indexeddb`), webmanifest integrity.
* Playwright e2e: boots a real `uvicorn` + the SvelteKit dev server and
  drives Chromium through the analyze flow (English + Hebrew RTL + error
  path).

What's still deferred
---------------------

* Deploy (Cloudflare Pages + custom domain + HTTPS) (**W9**).
* Observability + uptime + alerting (**W10**).

Local dev
---------

```bash
cd web/app
npm install

# unit tests + sync-integrity + RTL smoke
npm run sync-locale-tables
npm test

# live analyze: terminal 1 — boot the Python API
cd ../api
PYTHONPATH=../../pipeline:../../web/api \
  python -m uvicorn app.main:create_app --factory --port 8765

# terminal 2 — SvelteKit dev pointed at the dev API
cd ../app
VITE_API_BASE=http://127.0.0.1:8765 npm run dev

# e2e (boots both servers automatically)
npm run e2e:install   # one-off: downloads Chromium
npm run e2e

# Lighthouse budget (needs a prior `npm run build`)
npm run lhci
```

Boundary rules (enforced in CI)
-------------------------------

* `pipeline/` may not import `web.*`
  (`tools/import_graph_check.py`).
* Hebrew locale table is sourced from `pipeline/` only — the frontend
  copy is generated and gitignored.
* Build output ≤ 150 kB gzipped JS total
  (`scripts/check-build-budget.mjs`).
* No scoring logic in `web/app`: the UI is a thin display wrapper over
  `/api/analyze` responses.
* Service worker never caches non-2xx responses, and `/api/analyze`
  errors never leak into the cache
  (`$lib/sw/cacheRules.ts` + unit tests).
* PWA webmanifest's `icons[].src` paths point at files that actually
  exist (`tests/unit/manifest_icons.test.ts`).
