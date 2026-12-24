import { describe, expect, it } from 'vitest';
import {
  cacheName,
  isCacheable,
  selectStrategy,
  stalePredicate,
} from '../../src/lib/sw/cacheRules';

const SHELL = new Set<string>(['/', '/_app/immutable/entry.js', '/icons/icon.svg']);

function req(pathname: string, init: { method?: string; mode?: RequestMode } = {}) {
  return {
    method: init.method ?? 'GET',
    mode: init.mode,
    pathname,
    shellAssets: SHELL,
  };
}

describe('selectStrategy', () => {
  it('non-GET requests pass through untouched', () => {
    expect(selectStrategy(req('/api/analyze', { method: 'POST' }))).toBe('passthrough');
  });

  it('/api/analyze is network-only (never cached)', () => {
    expect(selectStrategy(req('/api/analyze'))).toBe('analyze-network-only');
  });

  it('/api/bi/* is cache-first', () => {
    expect(selectStrategy(req('/api/bi/manifest'))).toBe('bi-cache-first');
    expect(selectStrategy(req('/api/bi/v_bi_operational'))).toBe('bi-cache-first');
  });

  it('shell assets are served from cache', () => {
    expect(selectStrategy(req('/icons/icon.svg'))).toBe('shell-cache-only');
    expect(selectStrategy(req('/_app/immutable/entry.js'))).toBe('shell-cache-only');
  });

  it('page navigations use network-first with shell fallback', () => {
    expect(selectStrategy(req('/dashboard', { mode: 'navigate' }))).toBe('navigation-network-first');
  });

  it('unknown subresources passthrough rather than being speculatively cached', () => {
    expect(selectStrategy(req('/some/random.png'))).toBe('passthrough');
  });
});

describe('isCacheable', () => {
  it('rejects non-2xx', () => {
    expect(isCacheable(new Response('err', { status: 404 }))).toBe(false);
    expect(isCacheable(new Response('err', { status: 500 }))).toBe(false);
    expect(isCacheable(new Response('err', { status: 503 }))).toBe(false);
  });

  it('accepts 200 and 2xx edge values', () => {
    expect(isCacheable(new Response('ok', { status: 200 }))).toBe(true);
    expect(isCacheable(new Response('', { status: 204 }))).toBe(true);
  });

  it('rejects opaque responses', () => {
    // We can't construct an opaque Response under jsdom; stub the shape.
    const fake = { ok: true, status: 200, type: 'opaque' } as unknown as Response;
    expect(isCacheable(fake)).toBe(false);
  });

  it('rejects redirected-opaque responses', () => {
    const fake = { ok: true, status: 200, type: 'opaqueredirect' } as unknown as Response;
    expect(isCacheable(fake)).toBe(false);
  });
});

describe('cache versioning', () => {
  it('cacheName embeds the build version', () => {
    expect(cacheName('1.2.3')).toBe('ig-1.2.3');
  });

  it('stalePredicate keeps the current cache and nukes old `ig-*`', () => {
    const isStale = stalePredicate('ig-2.0.0');
    expect(isStale('ig-1.0.0')).toBe(true);
    expect(isStale('ig-2.0.0')).toBe(false);
    // Unrelated caches owned by other apps are left alone.
    expect(isStale('other-app-cache')).toBe(false);
  });
});
