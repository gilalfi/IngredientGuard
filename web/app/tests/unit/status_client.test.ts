import { afterEach, describe, expect, it, vi } from 'vitest';
import { probe } from '../../src/lib/api/status';

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

function stubFetch(stub: (input: RequestInfo | URL, init?: RequestInit) => Response | Promise<Response>) {
  globalThis.fetch = vi.fn(stub) as unknown as typeof fetch;
}

describe('probe()', () => {
  it('returns ok on 200 with status=ok', async () => {
    stubFetch(
      () =>
        new Response(
          JSON.stringify({
            status: 'ok',
            engine: 'ingredientguard',
            engine_version: '0.1.0',
            dataset_version: 'sample',
            uptime_seconds: 42,
          }),
          { status: 200, headers: { 'content-type': 'application/json' } },
        ),
    );
    const result = await probe();
    expect(result.state).toBe('ok');
    expect(result.payload?.dataset_version).toBe('sample');
    expect(result.payload?.uptime_seconds).toBe(42);
  });

  it('returns degraded on non-200', async () => {
    stubFetch(() => new Response('oops', { status: 503 }));
    const result = await probe();
    expect(result.state).toBe('degraded');
    expect(result.detail).toContain('503');
  });

  it('returns offline when fetch throws', async () => {
    stubFetch(() => {
      throw new TypeError('Failed to fetch');
    });
    const result = await probe();
    expect(result.state).toBe('offline');
    expect(result.detail?.toLowerCase()).toContain('failed to fetch');
  });

  it('returns offline on timeout', async () => {
    stubFetch(
      (_url, init) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener('abort', () =>
            reject(new DOMException('aborted', 'AbortError')),
          );
        }),
    );
    const result = await probe(undefined, 15);
    expect(result.state).toBe('offline');
    expect(result.detail).toBe('timeout');
  });

  it('honours an external AbortSignal', async () => {
    const ctrl = new AbortController();
    stubFetch(
      (_url, init) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener('abort', () =>
            reject(new DOMException('aborted', 'AbortError')),
          );
        }),
    );
    const pending = probe(ctrl.signal, 5_000);
    ctrl.abort();
    const result = await pending;
    expect(result.state).toBe('offline');
  });

  it('never sends a request body (no Content-Length on GET)', async () => {
    const seen: RequestInit[] = [];
    stubFetch((_url, init) => {
      seen.push(init!);
      return new Response(
        JSON.stringify({
          status: 'ok',
          engine: 'ingredientguard',
          engine_version: '0.1.0',
          dataset_version: null,
          uptime_seconds: 0,
        }),
        { status: 200, headers: { 'content-type': 'application/json' } },
      );
    });
    await probe();
    expect(seen[0].method).toBe('GET');
    expect(seen[0].body).toBeUndefined();
  });
});
