import { describe, expect, it, beforeEach } from 'vitest';
import { get } from 'svelte/store';
import {
  DEFAULT_LOCALE,
  SUPPORTED_LOCALES,
  bundleKeys,
  dir,
  directionFor,
  locale,
  setLocale,
  t,
  translate,
} from '../../src/lib/i18n';

beforeEach(() => {
  locale.set(DEFAULT_LOCALE);
});

describe('i18n store', () => {
  it('starts in the default locale', () => {
    expect(get(locale)).toBe('en');
    expect(get(dir)).toBe('ltr');
  });

  it('switches direction when Hebrew is selected', () => {
    setLocale('he');
    expect(get(locale)).toBe('he');
    expect(get(dir)).toBe('rtl');
  });

  it('ignores unknown locale values', () => {
    // @ts-expect-error — testing runtime guard
    setLocale('xx');
    expect(get(locale)).toBe('en');
  });

  it('translator falls back to the key when missing', () => {
    expect(get(t)('app.title')).toBe('IngredientGuard');
    expect(get(t)('this.key.does.not.exist')).toBe('this.key.does.not.exist');
  });

  it('translator reacts to locale changes', () => {
    expect(get(t)('nav.home')).toBe('Home');
    setLocale('he');
    expect(get(t)('nav.home')).toBe('בית');
  });
});

describe('directionFor', () => {
  it('maps he → rtl and anything else → ltr', () => {
    expect(directionFor('he')).toBe('rtl');
    expect(directionFor('en')).toBe('ltr');
  });
});

describe('bundle parity', () => {
  it('every supported locale exposes the same key set', () => {
    const [first, ...rest] = SUPPORTED_LOCALES;
    const expected = new Set(bundleKeys(first));
    for (const code of rest) {
      const actual = new Set(bundleKeys(code));
      const missing = [...expected].filter((k) => !actual.has(k));
      const extra = [...actual].filter((k) => !expected.has(k));
      expect(missing, `${code} is missing: ${missing.join(', ')}`).toEqual([]);
      expect(extra, `${code} has extra keys: ${extra.join(', ')}`).toEqual([]);
    }
  });

  it('non-trivial Hebrew values are actually Hebrew where expected', () => {
    // Guards against accidentally copying English into he.json for keys
    // that should be localized. Keys like `locale.he` (`עברית`) and the
    // tagline should contain Hebrew characters.
    const hebrewOnlyKeys = ['app.tagline', 'home.coming_soon'];
    const hebrewRange = /[֐-׿]/;
    for (const key of hebrewOnlyKeys) {
      expect(hebrewRange.test(translate('he', key)), key).toBe(true);
    }
  });
});
