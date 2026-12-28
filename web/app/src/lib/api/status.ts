// Health-probe client. Hits `GET /healthz` on an interval and reports
// one of three states to the UI:
//   * `ok`       — latest probe returned 200 with status=ok.
//   * `degraded` — latest probe returned any other HTTP status.
//   * `offline`  — fetch threw (network unreachable / DNS / CORS).
//
// No request body, no scoring, no PII. The probe only reads the health
// JSON (engine version + dataset version + uptime), which is public.

import { apiBase } from './analyze';

export type ServiceState = 'unknown' | 'ok' | 'degraded' | 'offline';

export interface HealthzPayload {
  status: string;
  engine: string;
  engine_version: string;
  dataset_version: string | null;
  uptime_seconds: number;
}

export interface ServiceStatus {
  state: ServiceState;
  updated_at: string;
  payload: HealthzPayload | null;
  detail?: string;
}

const DEFAULT_TIMEOUT_MS = 5_000;

export async function probe(signal?: AbortSignal, timeoutMs: number = DEFAULT_TIMEOUT_MS): Promise<ServiceStatus> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(new DOMException('timeout', 'AbortError')), timeoutMs);
  const combined = signal ? mergeSignals(signal, controller.signal) : controller.signal;
  const startedAt = new Date().toISOString();
  try {
    const resp = await fetch(`${apiBase()}/healthz`, {
      method: 'GET',
      headers: { Accept: 'application/json' },
      signal: combined,
      credentials: 'omit',
      cache: 'no-store',
    });
    if (!resp.ok) {
      return {
        state: 'degraded',
        updated_at: startedAt,
        payload: null,
        detail: `HTTP ${resp.status}`,
      };
    }
    const payload = (await resp.json()) as HealthzPayload;
    const state: ServiceState = payload?.status === 'ok' ? 'ok' : 'degraded';
    return { state, updated_at: startedAt, payload };
  } catch (err) {
    const detail =
      err instanceof DOMException && err.name === 'AbortError'
        ? 'timeout'
        : err instanceof Error
          ? err.message
          : 'offline';
    return { state: 'offline', updated_at: startedAt, payload: null, detail };
  } finally {
    clearTimeout(timer);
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
