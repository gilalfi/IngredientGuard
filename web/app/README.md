# IngredientGuard Web App

SvelteKit PWA shell (ADR-0001, PRs W5–W7). English + Hebrew (RTL)
layout, locale switcher, live analyze flow against the Python API, a
`/dashboard` route consuming the committed `/api/bi/*` snapshots, and a
build-time sync that pulls Hebrew ingredient terms from the pipeline so
the frontend never maintains its own copy.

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
  renders six panels (daily analyses, cache-hit rate, coverage,
  unmatched hotlist, score components, lineage-flow + dataset-quality
  tables). Shows a per-panel "snapshot unavailable" banner on 404 and a
  manifest banner surfacing the k-anonymity floor and redacted columns
  the Python snapshot tool enforced.
* `scripts/sync-locale-tables.mjs` — build-time copy from
  `pipeline/ingredientguard/locale_tables/`. Destination is gitignored.
* `scripts/check-build-budget.mjs` — fails `npm run build` when total
  gzipped JS exceeds 150 kB.
* Vitest unit tests: i18n, RTL, analyze client (fetch mocked), Report
  component rendering.
* Playwright e2e: boots a real `uvicorn` + the SvelteKit dev server and
  drives Chromium through the analyze flow (English + Hebrew RTL + error
  path).

What's still deferred
---------------------

* `web/app/src/routes/dashboard/` consuming `/api/bi/*` (W7).
* Service worker + install prompt + icon pack + Lighthouse budget (W8).
* Deploy (Cloudflare Pages + custom domain + HTTPS) (W9).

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
