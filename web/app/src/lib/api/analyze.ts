// Analyze client: thin wrapper around `fetch` for `POST /api/analyze`.
//
// The base URL defaults to the empty string (same-origin: when the SvelteKit
// app is deployed behind a reverse proxy that also hosts the Python API).
// Override with `VITE_API_BASE` at build time (Playwright e2e sets it to a
// dev uvicorn URL). The function never throws on a non-OK status — it
// returns a `AnalyzeFailure` so the UI can render a readable error.

import type { AnalyzeRequestBody, Report } from './types';

export interface AnalyzeOk {
  ok: true;
  report: Report;
}

export interface AnalyzeFailure {
  ok: false;
  status: number;
  detail: string;
}

export type AnalyzeResult = AnalyzeOk | AnalyzeFailure;

export interface AnalyzeOptions {
  /** AbortSignal from the caller (e.g. a form unmount) to cancel inflight. */
  signal?: AbortSignal;
  /** Soft deadline; the request aborts after this many ms if the caller
   *  didn't provide its own signal. Default 15 s. */
  timeoutMs?: number;
}

export function apiBase(): string {
  // Vite exposes VITE_* vars at build time via import.meta.env. We fall back
  // to an empty string so a production build defaults to same-origin.
  const base =
    (import.meta as unknown as { env?: Record<string, string> })?.env?.VITE_API_BASE ??
    '';
  return base.replace(/\/$/, '');
}

export async function analyze(
  body: AnalyzeRequestBody,
  options: AnalyzeOptions = {},
): Promise<AnalyzeResult> {
  const controller = new AbortController();
  const timeout = setTimeout(
    () => controller.abort(new DOMException('timeout', 'AbortError')),
    options.timeoutMs ?? 15_000,
  );
  const signal = options.signal
    ? mergeSignals(options.signal, controller.signal)
    : controller.signal;

  try {
    const resp = await fetch(`${apiBase()}/api/analyze`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
      signal,
      // Avoid caches on the deterministic analyze path.
      cache: 'no-store',
      credentials: 'omit',
    });
    if (!resp.ok) {
      const detail = await readDetail(resp);
      return { ok: false, status: resp.status, detail };
    }
    const report = (await resp.json()) as Report;
    return { ok: true, report };
  } catch (err) {
    const message =
      err instanceof DOMException && err.name === 'AbortError'
        ? 'request aborted'
        : err instanceof Error
          ? err.message
          : 'unknown error';
    return { ok: false, status: 0, detail: message };
  } finally {
    clearTimeout(timeout);
  }
}

async function readDetail(resp: Response): Promise<string> {
  try {
    const data = (await resp.json()) as { detail?: unknown; error?: unknown };
    if (typeof data.detail === 'string') return data.detail;
    if (data.error && typeof data.error === 'string') return data.error;
    return `HTTP ${resp.status}`;
  } catch {
    return `HTTP ${resp.status}`;
  }
}

function mergeSignals(a: AbortSignal, b: AbortSignal): AbortSignal {
  const controller = new AbortController();
  const forward = (reason: unknown) => controller.abort(reason);
  a.addEventListener('abort', () => forward(a.reason), { once: true });
  b.addEventListener('abort', () => forward(b.reason), { once: true });
  if (a.aborted) controller.abort(a.reason);
  if (b.aborted) controller.abort(b.reason);
  return controller.signal;
}
