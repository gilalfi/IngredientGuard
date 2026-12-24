// Telemetry transport: a bounded ring buffer feeding a long-lived Python
// sidecar over stdin NDJSON. Separate subprocess from the analysis engine so
// telemetry churn cannot affect analysis latency.
//
// Guarantees:
//   * `emit()` is synchronous, non-throwing, and O(1).
//   * When the buffer is full, newest events are dropped and the drop
//     counter is incremented. The producer is never blocked.
//   * If the sidecar fails to start, telemetry becomes a no-op for the rest
//     of the session and a single line is written to the output channel.
//   * `dispose()` drains the buffer, closes stdin, and waits briefly for
//     the sidecar to exit so a final `collector_health` can land.
//
// The `spawn` dependency is injected so tests can prove that a disabled
// collector never spawns anything.

import { spawn, type ChildProcessWithoutNullStreams, type SpawnOptions } from 'child_process';
import type { TelemetryEvent } from './events';

export interface CollectorOptions {
  pythonCommand: string;      // e.g. 'python3'
  pipelinePath: string;        // PYTHONPATH for the sidecar
  storePath: string;           // absolute path to telemetry.sqlite
  retentionDays?: number;      // default 90; passed as sidecar arg
  maxSize?: number;            // default 1024
  flushIntervalMs?: number;    // default 200
  shutdownTimeoutMs?: number;  // default 1000
}

const CONTROL_PREFIX = '__IG_CONTROL__';

export interface HealthSnapshot {
  enqueued: number;
  flushed: number;
  dropped: number;
  flushErrors: number;
}

export interface OutputSink {
  appendLine(line: string): void;
}

export type SpawnFn = (
  command: string,
  args: readonly string[],
  options: SpawnOptions,
) => ChildProcessWithoutNullStreams;

export interface CollectorDeps {
  spawn?: SpawnFn;
}

export interface Telemetry {
  emit(event: TelemetryEvent): void;
  health(): HealthSnapshot;
  dispose(): Promise<void>;
  /** Fire-and-forget structural control to the sidecar (e.g. reset).
   *  No-op on NullCollector. */
  sendControl(command: Record<string, unknown>): void;
}

// ---------- RingBuffer (unit-testable in isolation) ----------

export class RingBuffer<T> {
  private items: T[] = [];
  private _dropped = 0;

  constructor(private readonly maxSize: number) {
    if (maxSize < 1) {
      throw new Error('RingBuffer maxSize must be >= 1');
    }
  }

  push(item: T): boolean {
    if (this.items.length >= this.maxSize) {
      this._dropped += 1;
      return false;
    }
    this.items.push(item);
    return true;
  }

  drain(): T[] {
    const batch = this.items;
    this.items = [];
    return batch;
  }

  get size(): number {
    return this.items.length;
  }

  get dropped(): number {
    return this._dropped;
  }
}

// ---------- NullCollector (used when telemetry.enabled = false) ----------

export class NullCollector implements Telemetry {
  emit(_event: TelemetryEvent): void {
    // no-op
  }
  health(): HealthSnapshot {
    return { enqueued: 0, flushed: 0, dropped: 0, flushErrors: 0 };
  }
  async dispose(): Promise<void> {
    // no-op
  }
  sendControl(_command: Record<string, unknown>): void {
    // no-op
  }
}

// ---------- Collector ----------

export class Collector implements Telemetry {
  private readonly buffer: RingBuffer<TelemetryEvent>;
  private readonly flushIntervalMs: number;
  private readonly shutdownTimeoutMs: number;
  private child: ChildProcessWithoutNullStreams | undefined;
  private flushTimer: NodeJS.Timeout | undefined;
  private stdinReady = true;
  private disposed = false;
  private sawFatal = false;
  private _enqueued = 0;
  private _flushed = 0;
  private _flushErrors = 0;

  constructor(
    private readonly options: CollectorOptions,
    private readonly output: OutputSink,
    deps: CollectorDeps = {},
  ) {
    this.buffer = new RingBuffer(options.maxSize ?? 1024);
    this.flushIntervalMs = options.flushIntervalMs ?? 200;
    this.shutdownTimeoutMs = options.shutdownTimeoutMs ?? 1000;
    this.spawnImpl = deps.spawn ?? (spawn as unknown as SpawnFn);
  }

  private readonly spawnImpl: SpawnFn;

  start(): void {
    if (this.child || this.disposed || this.sawFatal) {
      return;
    }
    try {
      const env = { ...process.env, PYTHONPATH: this.options.pipelinePath };
      const args = ['-m', 'ingredientguard.telemetry.sidecar', this.options.storePath];
      if (this.options.retentionDays && this.options.retentionDays > 0) {
        args.push(String(Math.floor(this.options.retentionDays)));
      }
      const child = this.spawnImpl(
        this.options.pythonCommand,
        args,
        { env, windowsHide: true, stdio: ['pipe', 'pipe', 'pipe'] },
      );
      child.on('error', (err) => this.handleFatal(`sidecar spawn error: ${err.message}`));
      child.on('exit', (code, signalName) => {
        if (!this.disposed) {
          this.handleFatal(`sidecar exited early (code=${code}, signal=${signalName ?? 'none'})`);
        }
      });
      child.stdin.on('drain', () => {
        this.stdinReady = true;
      });
      child.stdin.on('error', () => {
        // stdin errors are reported via the 'error'/'exit' events; swallow.
      });
      this.child = child;
      this.flushTimer = setInterval(() => this.flush(), this.flushIntervalMs);
      if (typeof this.flushTimer.unref === 'function') {
        this.flushTimer.unref();
      }
    } catch (err) {
      this.handleFatal(`sidecar spawn threw: ${(err as Error).message}`);
    }
  }

  emit(event: TelemetryEvent): void {
    if (this.disposed || this.sawFatal) {
      return;
    }
    if (!this.child) {
      // start() was never called; treat as not-yet-active and drop silently.
      this.buffer.push(event);
      this._enqueued += 1;
      return;
    }
    if (this.buffer.push(event)) {
      this._enqueued += 1;
    }
  }

  private flush(): void {
    if (!this.child || !this.stdinReady || this.buffer.size === 0) {
      return;
    }
    const batch = this.buffer.drain();
    const payload = batch.map((e) => JSON.stringify(e)).join('\n') + '\n';
    const ok = this.child.stdin.write(payload, (err) => {
      if (err) {
        this._flushErrors += 1;
      }
    });
    if (!ok) {
      this.stdinReady = false;
    }
    this._flushed += batch.length;
  }

  private handleFatal(reason: string): void {
    if (this.sawFatal) {
      return;
    }
    this.sawFatal = true;
    this.output.appendLine(`IngredientGuard telemetry: disabled (${reason})`);
    if (this.flushTimer) {
      clearInterval(this.flushTimer);
      this.flushTimer = undefined;
    }
    this.child = undefined;
  }

  health(): HealthSnapshot {
    return {
      enqueued: this._enqueued,
      flushed: this._flushed,
      dropped: this.buffer.dropped,
      flushErrors: this._flushErrors,
    };
  }

  sendControl(command: Record<string, unknown>): void {
    if (this.disposed || this.sawFatal || !this.child) {
      return;
    }
    // Flush any pending events first so they land before the reset.
    this.stdinReady = true;
    this.flush();
    try {
      this.child.stdin.write(`${CONTROL_PREFIX} ${JSON.stringify(command)}\n`, (err) => {
        if (err) {
          this._flushErrors += 1;
        }
      });
    } catch {
      // stdin write errors propagate via existing error/exit handlers.
    }
  }

  async dispose(): Promise<void> {
    if (this.disposed) {
      return;
    }
    this.disposed = true;
    if (this.flushTimer) {
      clearInterval(this.flushTimer);
      this.flushTimer = undefined;
    }
    const child = this.child;
    this.child = undefined;
    if (!child) {
      return;
    }
    // Drain whatever is left synchronously before closing stdin.
    try {
      this.stdinReady = true;
      this.child = child;
      this.flush();
    } finally {
      this.child = undefined;
    }
    try {
      child.stdin.end();
    } catch {
      // ignore
    }
    await new Promise<void>((resolve) => {
      let done = false;
      const finish = () => {
        if (!done) {
          done = true;
          resolve();
        }
      };
      child.once('exit', finish);
      const timer = setTimeout(() => {
        try {
          child.kill();
        } catch {
          // ignore
        }
        finish();
      }, this.shutdownTimeoutMs);
      if (typeof timer.unref === 'function') {
        timer.unref();
      }
    });
  }
}

// ---------- Factory ----------

export function createTelemetry(
  enabled: boolean,
  options: CollectorOptions,
  output: OutputSink,
  deps: CollectorDeps = {},
): Telemetry {
  if (!enabled) {
    return new NullCollector();
  }
  const c = new Collector(options, output, deps);
  c.start();
  return c;
}
