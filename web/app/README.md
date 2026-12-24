# IngredientGuard Web App

SvelteKit PWA shell (ADR-0001, PR W5). English + Hebrew (RTL) layout,
locale-switcher, and the build-time sync that pulls Hebrew ingredient
terms from the Python pipeline so the frontend never maintains its own
copy.

What this PR ships
------------------

* SvelteKit 2 + Svelte 5 scaffold, static adapter.
* `+layout.svelte` with locale switcher and `<html dir>` / `<html lang>`
  sync.
* Minimal i18n store (`src/lib/i18n/index.ts`) backed by `en.json` and
  `he.json` bundles. Keys are parity-checked by `tests/unit/i18n.test.ts`.
* `scripts/sync-locale-tables.mjs`: copies
  `pipeline/ingredientguard/locale_tables/*.json` into
  `src/lib/i18n/locale-tables/`. The destination is gitignored; the
  pretest / prebuild hooks run the sync automatically.
* `scripts/check-build-budget.mjs`: enforces the ADR-0001 budget of
  **150 kB total gzipped JS** across the `build/` output. Runs after
  every `npm run build`.

What this PR does NOT ship (land in later PRs)
----------------------------------------------

* Any call to `/api/analyze` — this is a shell, not a working client (W6).
* Chart rendering for the BI dashboard route (W7).
* Service worker + install prompt + icon pack (W8).
* Deploy config (Cloudflare Pages, custom domain, HTTPS) (W9).

Local development
-----------------

```bash
cd web/app
npm install
npm run sync-locale-tables    # one-off; pretest/prebuild run this too
npm run dev                    # http://localhost:5173
npm test                       # vitest (unit + RTL smoke + sync integrity)
npm run build                  # vite build + build-budget assertion
npm run check                  # svelte-check / tsc
```

Boundary rules (enforced in CI)
-------------------------------

* `pipeline/` may not import `web.*`
  (`tools/import_graph_check.py`).
* The Hebrew locale table is sourced from `pipeline/` only; the frontend
  copy is generated and gitignored.
* Build-output gzipped JS stays under 150 kB total
  (`scripts/check-build-budget.mjs`).
