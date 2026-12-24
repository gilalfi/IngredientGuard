import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  BI_VIEWS,
  fetchDashboard,
  fetchManifest,
  fetchView,
} from '../../src/lib/api/bi';
import { COVERAGE, MANIFEST, OPERATIONAL, UNMATCHED } from '../fixtures/bi';

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

function routedFetch(routes: Record<string, { status?: number; body?: unknown }>) {
  globalThis.fetch = vi.fn(((input: RequestInfo | URL) => {
    const path = typeof input === 'string' ? new URL(input, 'http://x').pathname : (input as URL).pathname;
    const route = routes[path];
    if (!route) {
      return Promise.resolve(new Response(null, { status: 404 }));
    }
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

describe('BI client', () => {
  it('fetchManifest: parses on 200', async () => {
    routedFetch({ '/api/bi/manifest': { body: MANIFEST } });
    const result = await fetchManifest();
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.manifest.schema_version).toBe(1);
      expect(result.manifest.k_anonymity_floor).toBe(5);
      expect(result.manifest.redacted_columns).toContain('raw_text');
    }
  });

  it('fetchManifest: surfaces 404 without throwing', async () => {
    routedFetch({ '/api/bi/manifest': { status: 404 } });
    const result = await fetchManifest();
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.status).toBe(404);
    }
  });

  it('fetchView: parses rows on 200', async () => {
    routedFetch({ '/api/bi/v_bi_operational': { body: OPERATIONAL } });
    const result = await fetchView('v_bi_operational');
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.rows).toHaveLength(3);
      expect(result.rows[0].day).toBe('2026-12-22');
    }
  });

  it('fetchDashboard: hydrates all six views in one shot', async () => {
    routedFetch({
      '/api/bi/manifest': { body: MANIFEST },
      '/api/bi/v_bi_operational': { body: OPERATIONAL },
      '/api/bi/v_bi_coverage': { body: COVERAGE },
      '/api/bi/v_bi_unmatched_hotlist': { body: UNMATCHED },
      '/api/bi/v_bi_lineage_flow': { body: [] },
      '/api/bi/v_bi_score_components': { body: [] },
      '/api/bi/v_bi_dataset_quality': { body: [] },
    });
    const result = await fetchDashboard();
    expect(result.manifest).not.toBeNull();
    for (const view of BI_VIEWS) {
      expect(result.views[view]).not.toBeNull();
    }
    expect((result.views.v_bi_unmatched_hotlist ?? []).length).toBe(2);
  });

  it('fetchDashboard: reports per-view null when a snapshot is missing', async () => {
    routedFetch({
      '/api/bi/manifest': { body: MANIFEST },
      '/api/bi/v_bi_operational': { body: OPERATIONAL },
      // coverage snapshot missing
      '/api/bi/v_bi_unmatched_hotlist': { body: UNMATCHED },
      '/api/bi/v_bi_lineage_flow': { body: [] },
      '/api/bi/v_bi_score_components': { body: [] },
      '/api/bi/v_bi_dataset_quality': { body: [] },
    });
    const result = await fetchDashboard();
    expect(result.views.v_bi_coverage).toBeNull();
    expect(result.views.v_bi_operational).not.toBeNull();
  });

  it('BI_VIEWS mirrors the server allow-list exactly', () => {
    // Snapshot of the six views the Python side exposes. The frontend
    // must never fetch a view the server won't serve.
    expect([...BI_VIEWS]).toEqual([
      'v_bi_operational',
      'v_bi_coverage',
      'v_bi_unmatched_hotlist',
      'v_bi_lineage_flow',
      'v_bi_score_components',
      'v_bi_dataset_quality',
    ]);
  });
});
