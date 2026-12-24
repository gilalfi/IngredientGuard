import assert from 'node:assert/strict';
import { EventEmitter } from 'node:events';
import { Writable } from 'node:stream';
import { test } from 'node:test';
import {
  Collector,
  createTelemetry,
  NullCollector,
  RingBuffer,
  type CollectorDeps,
  type CollectorOptions,
  type OutputSink,
  type SpawnFn,
} from '../../extension/src/telemetry/collector';
import type { TelemetryEvent } from '../../extension/src/telemetry/events';

// ---------- RingBuffer ----------

test('RingBuffer: maxSize must be >= 1', () => {
  assert.throws(() => new RingBuffer(0));
});

test('RingBuffer: push until full, then drop and count', () => {
  const rb = new RingBuffer<number>(3);
  assert.equal(rb.push(1), true);
  assert.equal(rb.push(2), true);
  assert.equal(rb.push(3), true);
  assert.equal(rb.push(4), false);
  assert.equal(rb.push(5), false);
  assert.equal(rb.size, 3);
  assert.equal(rb.dropped, 2);
  assert.deepEqual(rb.drain(), [1, 2, 3]);
  assert.equal(rb.size, 0);
  // drain does not reset the drop counter — that is a monotonic session total.
  assert.equal(rb.dropped, 2);
});

test('RingBuffer: push after drain resumes accepting', () => {
  const rb = new RingBuffer<number>(2);
  rb.push(1);
  rb.push(2);
  rb.drain();
  assert.equal(rb.push(3), true);
  assert.equal(rb.push(4), true);
  assert.equal(rb.push(5), false);
  assert.equal(rb.dropped, 1);
});

// ---------- createTelemetry: disabled path never spawns ----------

const stubOptions: CollectorOptions = {
  pythonCommand: 'python3',
  pipelinePath: '/does/not/exist',
  storePath: '/tmp/ig-does-not-exist.sqlite',
};

const silentOutput: OutputSink = { appendLine: () => undefined };

function throwingSpawn(): SpawnFn {
  let calls = 0;
  const fn = (() => {
    calls += 1;
    throw new Error('spawn must not be called');
  }) as unknown as SpawnFn;
  (fn as unknown as { calls: () => number }).calls = () => calls;
  return fn;
}

test('createTelemetry(enabled=false): returns NullCollector and never spawns', async () => {
  const spawn = throwingSpawn();
  const t = createTelemetry(false, stubOptions, silentOutput, { spawn });
  assert.ok(t instanceof NullCollector);
  const event: TelemetryEvent = {
    type: 'session_start',
    session_id: '01',
    occurred_at: '2026-01-01T00:00:00Z',
    extension_version: '0.1.0',
    engine_version: '0.1.0',
    platform: 'linux',
  };
  for (let i = 0; i < 10; i += 1) {
    t.emit(event);
  }
  const h = t.health();
  assert.deepEqual(h, { enqueued: 0, flushed: 0, dropped: 0, flushErrors: 0 });
  await t.dispose();
  assert.equal((spawn as unknown as { calls: () => number }).calls(), 0);
});

// ---------- Collector with a fake sidecar: end-to-end transport ----------

interface FakeChild extends EventEmitter {
  stdin: Writable;
  stdout: EventEmitter;
  stderr: EventEmitter;
  kill: () => void;
  _received: string[];
}

function fakeChild(): FakeChild {
  const child = new EventEmitter() as FakeChild;
  const received: string[] = [];
  let exited = false;
  const emitExit = (code: number) => {
    if (!exited) {
      exited = true;
      setImmediate(() => child.emit('exit', code, null));
    }
  };
  const stdin = new Writable({
    write(chunk, _enc, cb) {
      received.push(chunk.toString());
      cb();
    },
    final(cb) {
      emitExit(0); // mimic a well-behaved sidecar exiting on EOF
      cb();
    },
  });
  child.stdin = stdin;
  child.stdout = new EventEmitter();
  child.stderr = new EventEmitter();
  child.kill = () => emitExit(0);
  child._received = received;
  return child;
}

function recordingSpawn(child: FakeChild): { fn: SpawnFn; calls: () => number } {
  let calls = 0;
  const fn = ((_cmd: string, _args: readonly string[], _opts: unknown) => {
    calls += 1;
    return child;
  }) as unknown as SpawnFn;
  return { fn, calls: () => calls };
}

test('createTelemetry(enabled=true): spawns the sidecar once and pipes NDJSON on flush', async () => {
  const child = fakeChild();
  const { fn, calls } = recordingSpawn(child);
  const deps: CollectorDeps = { spawn: fn };
  const t = createTelemetry(
    true,
    { ...stubOptions, flushIntervalMs: 20 },
    silentOutput,
    deps,
  ) as Collector;
  assert.equal(calls(), 1);

  const event: TelemetryEvent = {
    type: 'ui_event',
    session_id: '01',
    occurred_at: '2026-01-01T00:00:00Z',
    event_type: 'webview_open',
  };
  t.emit(event);
  t.emit(event);
  t.emit(event);

  // Wait for one flush tick.
  await new Promise((resolve) => setTimeout(resolve, 60));
  await t.dispose();

  const framed = child._received.join('').trim().split('\n').filter(Boolean);
  assert.equal(framed.length, 3);
  for (const line of framed) {
    const parsed = JSON.parse(line);
    assert.equal(parsed.type, 'ui_event');
    assert.equal(parsed.event_type, 'webview_open');
  }
  const h = t.health();
  assert.equal(h.enqueued, 3);
  assert.equal(h.dropped, 0);
  assert.equal(h.flushed, 3);
});

test('Collector: drop counter tracks overflow past maxSize', async () => {
  const child = fakeChild();
  const { fn } = recordingSpawn(child);
  const t = createTelemetry(
    true,
    { ...stubOptions, maxSize: 3, flushIntervalMs: 5_000 }, // long tick -> no drain mid-test
    silentOutput,
    { spawn: fn },
  ) as Collector;

  const event: TelemetryEvent = {
    type: 'ui_event',
    session_id: '01',
    occurred_at: '2026-01-01T00:00:00Z',
    event_type: 'hover_shown',
  };
  for (let i = 0; i < 10; i += 1) {
    t.emit(event);
  }
  const mid = t.health();
  assert.equal(mid.enqueued, 3);
  assert.equal(mid.dropped, 7);

  await t.dispose();
});

test('Collector: sendControl writes a prefixed line, no-op on NullCollector', async () => {
  const child = fakeChild();
  const { fn } = recordingSpawn(child);
  const t = createTelemetry(
    true,
    { ...stubOptions, flushIntervalMs: 20 },
    silentOutput,
    { spawn: fn },
  ) as Collector;

  // Buffered event should flush before the control line.
  t.emit({
    type: 'ui_event',
    session_id: '01',
    occurred_at: '2026-01-01T00:00:00Z',
    event_type: 'webview_open',
  });
  t.sendControl({ command: 'reset' });
  await new Promise((resolve) => setTimeout(resolve, 10));
  await t.dispose();

  const written = child._received.join('');
  assert.match(written, /__IG_CONTROL__ \{"command":"reset"\}/);
  // The ui_event frame landed before the control line.
  const uiIdx = written.indexOf('"ui_event"');
  const ctlIdx = written.indexOf('__IG_CONTROL__');
  assert.ok(uiIdx !== -1 && uiIdx < ctlIdx, 'ui_event must be flushed before the control line');

  // NullCollector.sendControl is a silent no-op (does not throw).
  const nul = createTelemetry(false, stubOptions, silentOutput, { spawn: fn });
  nul.sendControl({ command: 'reset' });
  await nul.dispose();
});

test('Collector: retentionDays is forwarded as the second sidecar argument', () => {
  const child = fakeChild();
  let capturedArgs: readonly string[] | undefined;
  const spawnSpy = ((_cmd: string, args: readonly string[]) => {
    capturedArgs = args;
    return child;
  }) as unknown as SpawnFn;
  createTelemetry(
    true,
    { ...stubOptions, retentionDays: 42 },
    silentOutput,
    { spawn: spawnSpy },
  );
  assert.ok(capturedArgs);
  assert.deepEqual(
    [...(capturedArgs ?? [])],
    ['-m', 'ingredientguard.telemetry.sidecar', stubOptions.storePath, '42'],
  );
});

test('Collector: sidecar early exit disables transport and logs once', async () => {
  const child = fakeChild();
  const { fn } = recordingSpawn(child);
  const lines: string[] = [];
  const output: OutputSink = { appendLine: (line) => lines.push(line) };

  const t = createTelemetry(
    true,
    { ...stubOptions, flushIntervalMs: 10 },
    output,
    { spawn: fn },
  ) as Collector;

  // Simulate the sidecar crashing right after spawn.
  child.emit('exit', 1, null);
  // A second exit should not log again.
  child.emit('exit', 1, null);

  assert.equal(lines.length, 1);
  assert.match(lines[0], /telemetry: disabled/);

  const event: TelemetryEvent = {
    type: 'ui_event',
    session_id: '01',
    occurred_at: '2026-01-01T00:00:00Z',
    event_type: 'webview_open',
  };
  t.emit(event); // must be a no-op after fatal
  const h = t.health();
  assert.equal(h.enqueued, 0);
  assert.equal(h.flushed, 0);

  await t.dispose();
});
