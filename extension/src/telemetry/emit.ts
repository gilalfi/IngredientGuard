// Small helpers for emitting the handful of events the extension owns
// directly (session lifecycle, UI interactions). The analysis_completed
// event comes from the Python engine via engine.ts stderr teeing; it is
// never constructed here.

import type { Telemetry } from './collector';
import type {
  SessionEndEvent,
  SessionStartEvent,
  TelemetryEvent,
  UiEvent,
} from './events';

function nowIso(): string {
  return new Date().toISOString();
}

export function emitSessionStart(
  telemetry: Telemetry,
  fields: Omit<SessionStartEvent, 'occurred_at'>,
): void {
  const event: TelemetryEvent = { type: 'session_start', occurred_at: nowIso(), ...fields };
  telemetry.emit(event);
}

export function emitSessionEnd(telemetry: Telemetry, session_id: string): void {
  const payload: SessionEndEvent = { session_id, occurred_at: nowIso() };
  telemetry.emit({ type: 'session_end', ...payload });
}

export function emitUiEvent(
  telemetry: Telemetry,
  session_id: string,
  event_type: string,
  options: { report_fingerprint?: string; payload?: Record<string, unknown> } = {},
): void {
  const payload: UiEvent = {
    session_id,
    occurred_at: nowIso(),
    event_type,
    report_fingerprint: options.report_fingerprint,
    payload: options.payload ? JSON.stringify(options.payload) : undefined,
  };
  telemetry.emit({ type: 'ui_event', ...payload });
}
