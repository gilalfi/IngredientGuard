import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { render, screen, fireEvent } from '@testing-library/svelte';
import LocaleSwitcher from '../../src/lib/components/LocaleSwitcher.svelte';
import Layout from '../../src/routes/+layout.svelte';
import { locale, DEFAULT_LOCALE, dir } from '../../src/lib/i18n';
import { get } from 'svelte/store';

beforeEach(() => {
  locale.set(DEFAULT_LOCALE);
  document.documentElement.dir = 'ltr';
  document.documentElement.lang = 'en';
});

afterEach(() => {
  locale.set(DEFAULT_LOCALE);
});

describe('RTL smoke', () => {
  it('store flips to rtl when locale becomes he', () => {
    expect(get(dir)).toBe('ltr');
    locale.set('he');
    expect(get(dir)).toBe('rtl');
  });

  it('mounting the layout syncs <html dir> with the active locale', async () => {
    render(Layout);
    // onMount subscribes to the dir store; initial push should run.
    await Promise.resolve();
    expect(document.documentElement.dir).toBe('ltr');

    locale.set('he');
    await Promise.resolve();
    expect(document.documentElement.dir).toBe('rtl');
    expect(document.documentElement.lang).toBe('he');
  });

  it('LocaleSwitcher updates the store when the user picks Hebrew', async () => {
    render(LocaleSwitcher);
    const select = screen.getByTestId('locale-select') as HTMLSelectElement;
    expect(get(locale)).toBe('en');
    await fireEvent.change(select, { target: { value: 'he' } });
    expect(get(locale)).toBe('he');
    expect(get(dir)).toBe('rtl');
  });
});
