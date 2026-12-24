import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { analyze } from '../../src/lib/api/analyze';
import { SAMPLE_REPORT } from '../fixtures/report';

const originalFetch = globalThis.fetch;

beforeEach(() => {
  // Each test installs its own fetch stub; restore after.
});

afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

function stubFetch(stub: (input: RequestInfo | URL, init?: RequestInit) => Response | Promise<Response>) {
  globalThis.fetch = vi.fn(stub) as unknown as typeof fetch;
}

describe('analyze client', () => {
  it('posts JSON to /api/analyze and returns the parsed report', async () => {
    const seen: RequestInit[] = [];
    stubFetch((_url, init) => {
      seen.push(init!);
      return new Response(JSON.stringify(SAMPLE_REPORT), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      });
    });
    const result = await analyze({ text: 'sugar, palm oil' });
    expect(result.ok).toBe(true);
    if (result.ok) {
      expect(result.report.score).toBe(32);
      expect(result.report.grade).toBe('E');
      expect(result.report.engine.fingerprint).toMatch(/^[0-9a-f]+/);
    }
    expect(seen).toHaveLength(1);
    expect(seen[0].method).toBe('POST');
    expect((seen[0].headers as Record<string, string>)['Content-Type']).toBe('application/json');
    expect(JSON.parse(seen[0].body as string)).toEqual({ text: 'sugar, palm oil' });
  });

  it('surfaces 4xx detail without throwing', async () => {
    stubFetch(
      () =>
        new Response(JSON.stringify({ detail: 'request body exceeds 32768 bytes' }), {
          status: 413,
          headers: { 'content-type': 'application/json' },
        }),
    );
    const result = await analyze({ text: 'x'.repeat(100_000) });
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.status).toBe(413);
      expect(result.detail).toContain('exceeds');
    }
  });

  it('wraps network failures in a readable error', async () => {
    stubFetch(() => {
      throw new TypeError('Failed to fetch');
    });
    const result = await analyze({ text: 'sugar' });
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.status).toBe(0);
      expect(result.detail.toLowerCase()).toContain('failed to fetch');
    }
  });

  it('aborts via the timeout when the server hangs', async () => {
    stubFetch(
      (_url, init) =>
        new Promise<Response>((_resolve, reject) => {
          // Reject when the abort signal fires.
          const signal = init?.signal;
          if (signal) {
            signal.addEventListener('abort', () =>
              reject(new DOMException('aborted', 'AbortError')),
            );
          }
        }),
    );
    const result = await analyze({ text: 'sugar' }, { timeoutMs: 20 });
    expect(result.ok).toBe(false);
    if (!result.ok) {
      expect(result.status).toBe(0);
      expect(result.detail.toLowerCase()).toContain('abort');
    }
  });

  it('honours a caller-supplied AbortSignal', async () => {
    const ctrl = new AbortController();
    stubFetch(
      (_url, init) =>
        new Promise<Response>((_resolve, reject) => {
          init?.signal?.addEventListener('abort', () =>
            reject(new DOMException('aborted', 'AbortError')),
          );
        }),
    );
    const pending = analyze({ text: 'sugar' }, { signal: ctrl.signal });
    ctrl.abort();
    const result = await pending;
    expect(result.ok).toBe(false);
  });
});
