import { afterEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/svelte';
import Dashboard from '../../src/routes/dashboard/+page.svelte';
import {
  COMPONENTS,
  COVERAGE,
  LINEAGE,
  MANIFEST,
  OPERATIONAL,
  QUALITY,
  UNMATCHED,
} from '../fixtures/bi';
import {
  MARKET_CATEGORY_SUMMARY,
  MARKET_MANIFEST,
  MARKET_TOP_OFFENDERS,
} from '../fixtures/market';

const originalFetch = globalThis.fetch;

function stubFetch(routes: Record<string, { status?: number; body?: unknown }>) {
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

const FULL_ROUTES = {
  '/api/bi/manifest': { body: MANIFEST },
  '/api/bi/v_bi_operational': { body: OPERATIONAL },
  '/api/bi/v_bi_coverage': { body: COVERAGE },
  '/api/bi/v_bi_unmatched_hotlist': { body: UNMATCHED },
  '/api/bi/v_bi_lineage_flow': { body: LINEAGE },
  '/api/bi/v_bi_score_components': { body: COMPONENTS },
  '/api/bi/v_bi_dataset_quality': { body: QUALITY },
  '/api/bi/market/manifest': { body: MARKET_MANIFEST },
  '/api/bi/market/market_category_summary': { body: MARKET_CATEGORY_SUMMARY },
  '/api/bi/market/market_top_offenders': { body: MARKET_TOP_OFFENDERS },
};

afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

describe('Dashboard tabs', () => {
  it('Market BI is the default tab after load', async () => {
    stubFetch(FULL_ROUTES);
    render(Dashboard);
    await waitFor(() => expect(screen.queryByTestId('market-tab')).not.toBeNull());
    expect(screen.getByTestId('tab-market').getAttribute('aria-selected')).toBe('true');
    expect(screen.getByTestId('tab-observability').getAttribute('aria-selected')).toBe('false');
  });

  it('Switching to the Observability tab renders the user-telemetry panels', async () => {
    stubFetch(FULL_ROUTES);
    render(Dashboard);
    await waitFor(() => expect(screen.queryByTestId('market-tab')).not.toBeNull());
    await fireEvent.click(screen.getByTestId('tab-observability'));
    await waitFor(() =>
      expect(screen.queryByTestId('observability-tab')).not.toBeNull(),
    );
    expect(screen.queryByTestId('market-tab')).toBeNull();
    // Observability banner still carries the k-anonymity floor.
    expect(screen.getByTestId('k-anonymity-floor').textContent).toContain('5');
  });

  it('Market tab graceful fallbacks when server returns 404', async () => {
    stubFetch({
      ...FULL_ROUTES,
      '/api/bi/market/manifest': { status: 404 },
      '/api/bi/market/market_category_summary': { status: 404 },
      '/api/bi/market/market_top_offenders': { status: 404 },
    });
    render(Dashboard);
    await waitFor(() => expect(screen.queryByTestId('market-manifest-missing')).not.toBeNull());
    expect(screen.getByTestId('market-summary-unavailable')).toBeInTheDocument();
    expect(screen.getByTestId('market-offenders-unavailable')).toBeInTheDocument();
  });

  it('Observability tab graceful fallbacks when user-telemetry snapshots are missing', async () => {
    stubFetch({
      ...FULL_ROUTES,
      '/api/bi/v_bi_unmatched_hotlist': { status: 404 },
    });
    render(Dashboard);
    // Switch to Observability so the fallback renders.
    await waitFor(() => expect(screen.queryByTestId('market-tab')).not.toBeNull());
    await fireEvent.click(screen.getByTestId('tab-observability'));
    await waitFor(() =>
      expect(screen.queryByTestId('panel-unavailable-unmatched')).not.toBeNull(),
    );
  });

  it('No raw_text / normalized_text ever appears in the rendered DOM', async () => {
    // Pollute both snapshot payloads and assert neither side leaks.
    const pollutedUnmatched = (UNMATCHED as Record<string, unknown>[]).map((row) => ({
      ...row,
      raw_text: 'LEAKED_UT_RAW',
      normalized_text: 'LEAKED_UT_NORM',
      sample_raw_text: 'LEAKED_UT_SAMPLE',
    }));
    const pollutedMarketOffenders = {
      ...MARKET_TOP_OFFENDERS,
      offenders: MARKET_TOP_OFFENDERS.offenders.map((o) => ({
        ...o,
        raw_text: 'LEAKED_MK_RAW',
        normalized_text: 'LEAKED_MK_NORM',
      })),
    };
    stubFetch({
      ...FULL_ROUTES,
      '/api/bi/v_bi_unmatched_hotlist': { body: pollutedUnmatched },
      '/api/bi/market/market_top_offenders': { body: pollutedMarketOffenders },
    });
    const { container } = render(Dashboard);
    await waitFor(() => expect(screen.queryByTestId('market-tab')).not.toBeNull());
    await fireEvent.click(screen.getByTestId('tab-observability'));
    await waitFor(() => expect(screen.queryByTestId('observability-tab')).not.toBeNull());
    const html = container.innerHTML;
    for (const canary of [
      'LEAKED_UT_RAW',
      'LEAKED_UT_NORM',
      'LEAKED_UT_SAMPLE',
      'LEAKED_MK_RAW',
      'LEAKED_MK_NORM',
    ]) {
      expect(html).not.toContain(canary);
    }
  });
});
