import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  MARKET_VIEWS,
  fetchMarketBI,
  fetchMarketManifest,
} from '../../src/lib/api/bi';
import {
  MARKET_CATEGORY_SUMMARY,
  MARKET_MANIFEST,
  MARKET_TOP_OFFENDERS,
} from '../fixtures/market';

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

function routedFetch(routes: Record<string, { status?: number; body?: unknown }>) {
  globalThis.fetch = vi.fn(((input: RequestInfo | URL) => {
    const path = typeof input === 'string' ? new URL(input, 'http://x').pathname : (input as URL).pathname;
    const route = routes[path];
    if (!route) return Promise.resolve(new Response(null, { status: 404 }));
    const status = route.status ?? 200;
    const body = route.body == null ? '' : JSON.stringify(route.body);
    return Promise.resolve(
      new Response(body, {
        status,
        headers: body ? { 'content-type': 'application/json' } : undefined,
      }),
    );
  }) as unknown as typeof fetch);
}

describe('Market BI client', () => {
  it('MARKET_VIEWS mirrors the server allow-list', () => {
    expect([...MARKET_VIEWS]).toEqual(['market_category_summary', 'market_top_offenders']);
  });

  it('fetchMarketManifest parses the public-catalogue manifest', async () => {
    routedFetch({ '/api/bi/market/manifest': { body: MARKET_MANIFEST } });
    const result = await fetchMarketManifest();
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.manifest.kind).toBe('market');
      expect(result.manifest.moh_thresholds_per_100g.sugars_g).toBe(22.5);
    }
  });

  it('fetchMarketBI hydrates manifest + both views', async () => {
    routedFetch({
      '/api/bi/market/manifest': { body: MARKET_MANIFEST },
      '/api/bi/market/market_category_summary': { body: MARKET_CATEGORY_SUMMARY },
      '/api/bi/market/market_top_offenders': { body: MARKET_TOP_OFFENDERS },
    });
    const result = await fetchMarketBI();
    expect(result.manifest).not.toBeNull();
    expect(result.categorySummary?.categories).toHaveLength(2);
    expect(result.topOffenders?.offenders).toHaveLength(2);
  });

  it('fetchMarketBI reports per-view null on 404', async () => {
    routedFetch({
      '/api/bi/market/manifest': { body: MARKET_MANIFEST },
      // category summary missing
      '/api/bi/market/market_top_offenders': { body: MARKET_TOP_OFFENDERS },
    });
    const result = await fetchMarketBI();
    expect(result.categorySummary).toBeNull();
    expect(result.topOffenders).not.toBeNull();
  });

  it('manifest-only 404 leaves views intact', async () => {
    routedFetch({
      '/api/bi/market/manifest': { status: 404 },
      '/api/bi/market/market_category_summary': { body: MARKET_CATEGORY_SUMMARY },
      '/api/bi/market/market_top_offenders': { body: MARKET_TOP_OFFENDERS },
    });
    const result = await fetchMarketBI();
    expect(result.manifest).toBeNull();
    expect(result.manifestError).toBeDefined();
    expect(result.categorySummary).not.toBeNull();
  });
});
