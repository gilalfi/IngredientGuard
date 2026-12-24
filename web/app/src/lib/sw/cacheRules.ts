// Pure cache policy for the service worker.
//
// Exports testable helpers that don't touch service-worker globals so
// Vitest can exercise them under jsdom. The actual worker in
// `src/service-worker.ts` is a thin event-glue that calls these.

export type FetchStrategy =
  | 'shell-cache-only'
  | 'bi-cache-first'
  | 'analyze-network-only'
  | 'navigation-network-first'
  | 'passthrough';

export interface CachePolicyInput {
  /** `GET`, `POST`, etc. */
  method: string;
  /** `request.mode` — relevant for navigation requests. */
  mode: RequestMode | undefined;
  /** Same-origin URL (pathname is what we route on). */
  pathname: string;
  /** Pathnames of assets built by SvelteKit (`build` + `files` + prerendered). */
  shellAssets: ReadonlySet<string>;
}

/** Decide how the SW should handle a given request. */
export function selectStrategy(input: CachePolicyInput): FetchStrategy {
  if (input.method.toUpperCase() !== 'GET') {
    return 'passthrough';
  }
  if (input.pathname === '/api/analyze') {
    return 'analyze-network-only';
  }
  if (input.pathname.startsWith('/api/bi/')) {
    return 'bi-cache-first';
  }
  if (input.shellAssets.has(input.pathname)) {
    return 'shell-cache-only';
  }
  if (input.mode === 'navigate') {
    return 'navigation-network-first';
  }
  return 'passthrough';
}

/** Only 2xx *basic* / *cors* / *default* responses are safe to cache.
 *  Opaque responses are kept out of the shell cache to avoid pinning a
 *  broken third-party. Errors never land in the cache. */
export function isCacheable(response: Response): boolean {
  if (!response) return false;
  if (!response.ok) return false; // 4xx, 5xx
  if (response.status < 200 || response.status >= 300) return false;
  const type = response.type;
  // In unit tests Response.type is 'default'; real SW sees 'basic'/'cors'.
  if (type === 'opaque' || type === 'opaqueredirect') return false;
  return true;
}

/** Deterministic cache name for the current build. */
export function cacheName(version: string): string {
  return `ig-${version}`;
}

/** Old caches to delete during `activate`. */
export function stalePredicate(current: string): (name: string) => boolean {
  return (name) => name.startsWith('ig-') && name !== current;
}
