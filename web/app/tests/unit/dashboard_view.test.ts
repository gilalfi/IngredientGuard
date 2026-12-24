import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/svelte';
import Dashboard from '../../src/routes/dashboard/+page.svelte';
import {
  COVERAGE,
  LINEAGE,
  MANIFEST,
  OPERATIONAL,
  QUALITY,
  UNMATCHED,
  COMPONENTS,
} from '../fixtures/bi';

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
};

beforeEach(() => {
  stubFetch(FULL_ROUTES);
});

afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

describe('Dashboard page', () => {
  it('renders the manifest banner with k-anonymity floor + redacted columns', async () => {
    render(Dashboard);
    await waitFor(() => expect(screen.queryByTestId('dashboard-manifest')).not.toBeNull());
    const banner = screen.getByTestId('dashboard-manifest');
    expect(banner.textContent).toContain('2026-12-24');
    expect(banner.textContent).toContain('sample-2026.12+abc123');
    expect(screen.getByTestId('k-anonymity-floor').textContent).toContain('5');
    expect(banner.textContent).toContain('raw_text');
  });

  it('renders all six BI panels end-to-end', async () => {
    const { container } = render(Dashboard);
    await waitFor(() => {
      const charts = container.querySelectorAll('[data-testid="line-chart"], [data-testid="bar-chart"]');
      expect(charts.length).toBeGreaterThanOrEqual(5);
    });
    // Tables for lineage + dataset quality.
    expect(screen.getByTestId('table-lineage')).toBeInTheDocument();
    expect(screen.getByTestId('table-quality')).toBeInTheDocument();
  });

  it('shows a "snapshot unavailable" panel when a view returns 404', async () => {
    stubFetch({
      ...FULL_ROUTES,
      '/api/bi/v_bi_unmatched_hotlist': { status: 404 },
    });
    render(Dashboard);
    await waitFor(() => {
      expect(screen.queryByTestId('panel-unavailable-unmatched')).not.toBeNull();
    });
  });

  it('shows the manifest-missing banner when the manifest is 404', async () => {
    stubFetch({
      ...FULL_ROUTES,
      '/api/bi/manifest': { status: 404 },
    });
    render(Dashboard);
    await waitFor(() => {
      expect(screen.queryByTestId('dashboard-manifest-missing')).not.toBeNull();
    });
  });

  it('never renders raw_text or normalized_text column values in the DOM', async () => {
    // Even if the server regressed and shipped these columns, the dashboard
    // renderer does not read them anywhere, so the values cannot leak.
    const unsafeUnmatched = UNMATCHED.map((row, i) => ({
      ...row,
      raw_text: `LEAKED_RAW_${i}`,
      normalized_text: `LEAKED_NORM_${i}`,
      sample_raw_text: `LEAKED_SAMPLE_${i}`,
    }));
    stubFetch({
      ...FULL_ROUTES,
      '/api/bi/v_bi_unmatched_hotlist': { body: unsafeUnmatched },
    });
    const { container } = render(Dashboard);
    await waitFor(() => expect(container.querySelectorAll('[data-testid="bar-chart"]').length).toBeGreaterThanOrEqual(1));
    const html = container.innerHTML;
    expect(html).not.toContain('LEAKED_RAW_');
    expect(html).not.toContain('LEAKED_NORM_');
    expect(html).not.toContain('LEAKED_SAMPLE_');
  });
});
