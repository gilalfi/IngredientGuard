import { afterEach, describe, expect, it, vi } from 'vitest';
import { render, screen, waitFor } from '@testing-library/svelte';
import StatusIndicator from '../../src/lib/components/StatusIndicator.svelte';

const originalFetch = globalThis.fetch;

afterEach(() => {
  globalThis.fetch = originalFetch;
  vi.restoreAllMocks();
});

function stubFetch(stub: (input: RequestInfo | URL, init?: RequestInit) => Response | Promise<Response>) {
  globalThis.fetch = vi.fn(stub) as unknown as typeof fetch;
}

describe('<StatusIndicator>', () => {
  it('renders the "ok" state after a successful probe', async () => {
    stubFetch(
      () =>
        new Response(
          JSON.stringify({
            status: 'ok',
            engine: 'ingredientguard',
            engine_version: '0.1.0',
            dataset_version: 'sample',
            uptime_seconds: 7,
          }),
          { status: 200 },
        ),
    );
    render(StatusIndicator, { props: { pollMs: 100_000 } });
    const indicator = await screen.findByTestId('status-indicator');
    await waitFor(() => expect(indicator.getAttribute('data-state')).toBe('ok'));
    const title = indicator.getAttribute('title') ?? '';
    expect(title).toContain('engine 0.1.0');
    expect(title).toContain('dataset sample');
    expect(title).toContain('uptime 7s');
  });

  it('renders degraded on 5xx', async () => {
    stubFetch(() => new Response('err', { status: 503 }));
    render(StatusIndicator, { props: { pollMs: 100_000 } });
    const indicator = await screen.findByTestId('status-indicator');
    await waitFor(() => expect(indicator.getAttribute('data-state')).toBe('degraded'));
  });

  it('renders offline when fetch throws', async () => {
    stubFetch(() => {
      throw new TypeError('offline');
    });
    render(StatusIndicator, { props: { pollMs: 100_000 } });
    const indicator = await screen.findByTestId('status-indicator');
    await waitFor(() => expect(indicator.getAttribute('data-state')).toBe('offline'));
  });

  it('stops polling after unmount (no fetch after destroy)', async () => {
    let calls = 0;
    stubFetch(() => {
      calls += 1;
      return new Response(
        JSON.stringify({
          status: 'ok',
          engine: 'ingredientguard',
          engine_version: '0.1.0',
          dataset_version: null,
          uptime_seconds: 0,
        }),
        { status: 200 },
      );
    });
    const { unmount } = render(StatusIndicator, { props: { pollMs: 25 } });
    await waitFor(() => expect(calls).toBeGreaterThan(0));
    const snapshot = calls;
    unmount();
    // Wait past several intervals; call count should not grow.
    await new Promise((resolve) => setTimeout(resolve, 80));
    expect(calls).toBeLessThanOrEqual(snapshot + 1);
  });
});
