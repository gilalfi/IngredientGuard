// Minimal i18n store: classic Svelte writable + derived. No external deps.
//
// The UI bundles here cover shell strings only. The *ingredient-term* side
// of Hebrew is handled by `pipeline/ingredientguard/locale_tables/he.json`,
// which is sync-copied into `src/lib/i18n/locale-tables/he.json` at build
// time by `scripts/sync-locale-tables.mjs`. The web app treats the pipeline
// copy as the source of truth and never edits it directly.

import { derived, writable, type Readable } from 'svelte/store';
import en from './en.json';
import he from './he.json';

export type Locale = 'en' | 'he';
export type Direction = 'ltr' | 'rtl';

export const SUPPORTED_LOCALES: readonly Locale[] = ['en', 'he'] as const;
export const DEFAULT_LOCALE: Locale = 'en';

const bundles: Record<Locale, Record<string, string>> = { en, he };

const RTL_LOCALES: ReadonlySet<Locale> = new Set(['he']);

export const locale = writable<Locale>(DEFAULT_LOCALE);

/** Document direction derived from the active locale. */
export const dir: Readable<Direction> = derived(locale, ($l) =>
  RTL_LOCALES.has($l) ? 'rtl' : 'ltr',
);

/** Translator derived from the active bundle. Missing keys return the key
 *  itself so missing-translation bugs surface at the UI rather than silently
 *  rendering empty strings. */
export const t: Readable<(key: string) => string> = derived(locale, ($l) => {
  const bundle = bundles[$l];
  return (key: string) => bundle[key] ?? key;
});

/** Imperative setter for components that don't want to import `locale`. */
export function setLocale(next: Locale): void {
  if (SUPPORTED_LOCALES.includes(next)) {
    locale.set(next);
  }
}

/** Inverse of `dir`: which locale implies which direction. Exposed for
 *  tests so they can assert the mapping without importing a store. */
export function directionFor(l: Locale): Direction {
  return RTL_LOCALES.has(l) ? 'rtl' : 'ltr';
}

/** Translation lookup that doesn't need a store subscription (useful for
 *  Node-level tests of the bundles). */
export function translate(l: Locale, key: string): string {
  return bundles[l][key] ?? key;
}

export function bundleKeys(l: Locale): string[] {
  return Object.keys(bundles[l]);
}
