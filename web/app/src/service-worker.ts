/// <reference types="@sveltejs/kit" />
// Service worker: thin event-glue around the pure policy helpers in
// `$lib/sw/cacheRules`. SvelteKit builds + auto-registers this file.
//
// Cache keys are versioned by SvelteKit's build hash so a new deploy
// invalidates the shell. `/api/analyze` is always network; a network
// failure returns a safe offline-fallback JSON so the client's existing
// AnalyzeFailure path fires. `/api/bi/*` is cache-first with background
// revalidation because snapshots are immutable per generation.

import { build, files, prerendered, version } from '$service-worker';

import {
  cacheName,
  isCacheable,
  selectStrategy,
  stalePredicate,
  type FetchStrategy,
} from '$lib/sw/cacheRules';

declare const self: ServiceWorkerGlobalScope;

const CACHE = cacheName(version);
const SHELL_ASSETS = new Set<string>([...build, ...files, ...prerendered]);

self.addEventListener('install', (event) => {
  event.waitUntil(
    (async () => {
      const cache = await caches.open(CACHE);
      await cache.addAll([...SHELL_ASSETS]);
      await self.skipWaiting();
    })(),
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    (async () => {
      const names = await caches.keys();
      const isStale = stalePredicate(CACHE);
      await Promise.all(names.filter(isStale).map((name) => caches.delete(name)));
      await self.clients.claim();
    })(),
  );
});

self.addEventListener('fetch', (event) => {
  const request = event.request;
  if (new URL(request.url).origin !== self.location.origin) {
    return; // Let cross-origin fetches pass through untouched.
  }
  const strategy = selectStrategy({
    method: request.method,
    mode: request.mode,
    pathname: new URL(request.url).pathname,
    shellAssets: SHELL_ASSETS,
  });
  if (strategy === 'passthrough') return;
  event.respondWith(handle(request, strategy));
});

async function handle(request: Request, strategy: FetchStrategy): Promise<Response> {
  const cache = await caches.open(CACHE);
  switch (strategy) {
    case 'shell-cache-only': {
      const hit = await cache.match(request);
      return hit ?? fetch(request);
    }
    case 'bi-cache-first': {
      const hit = await cache.match(request);
      if (hit) {
        // Revalidate in the background; don't block the response on it.
        event_update(request, cache);
        return hit;
      }
      return fetchAndMaybeCache(request, cache);
    }
    case 'analyze-network-only': {
      try {
        return await fetch(request);
      } catch {
        return offlineAnalyzeFallback();
      }
    }
    case 'navigation-network-first': {
      try {
        const response = await fetch(request);
        if (isCacheable(response)) {
          cache.put(request, response.clone());
        }
        return response;
      } catch {
        const cachedShell = await cache.match('/') ?? await cache.match('/index.html');
        return cachedShell ?? offlineShellFallback();
      }
    }
    default:
      return fetch(request);
  }
}

function event_update(request: Request, cache: Cache): void {
  // Fire-and-forget revalidation; never surface a failure to the caller.
  void fetchAndMaybeCache(request, cache).catch(() => undefined);
}

async function fetchAndMaybeCache(request: Request, cache: Cache): Promise<Response> {
  const response = await fetch(request);
  if (isCacheable(response)) {
    cache.put(request, response.clone());
  }
  return response;
}

function offlineAnalyzeFallback(): Response {
  const body = JSON.stringify({
    detail: 'offline — the analyze endpoint is unreachable',
  });
  return new Response(body, {
    status: 503,
    headers: {
      'Content-Type': 'application/json',
      'Cache-Control': 'no-store',
      'X-IG-Offline': '1',
    },
  });
}

function offlineShellFallback(): Response {
  return new Response(
    '<!doctype html><title>Offline</title><body style="font-family:system-ui;padding:24px"><h1>You are offline</h1><p>IngredientGuard needs network for live analysis. Cached reports in your history still open.</p></body>',
    { status: 503, headers: { 'Content-Type': 'text/html' } },
  );
}
