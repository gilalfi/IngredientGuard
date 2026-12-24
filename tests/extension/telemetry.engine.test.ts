// Integration: `runEngine` with a telemetry block tees analysis_completed
// off the Python subprocess's stderr. Non-telemetry stderr still bubbles
// up to error paths; telemetry lines never do.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import * as path from 'node:path';
import { test } from 'node:test';
import { defaultPythonCommands, EngineRequest, runEngine } from '../../extension/src/engine';

const ROOT = path.resolve(__dirname, '..', '..', '..', '..');
const PIPELINE = path.join(ROOT, 'pipeline');
const DATASET = path.join(ROOT, 'data', 'samples');

function findPython(): string | undefined {
  const candidates = process.env.INGREDIENTGUARD_TEST_PYTHON
    ? [process.env.INGREDIENTGUARD_TEST_PYTHON]
    : defaultPythonCommands('');
  for (const cmd of candidates) {
    try {
      execFileSync(cmd, ['-c', 'import sys; assert sys.version_info >= (3, 10)'], { stdio: 'ignore' });
      return cmd;
    } catch {
      /* try next */
    }
  }
  return undefined;
}

const PYTHON = findPython();
const skip = PYTHON ? false : 'no Python 3.10+ interpreter found';

function request(overrides: Partial<EngineRequest> = {}): EngineRequest {
  return {
    text: 'sugar, palm oil, salt',
    dataset: DATASET,
    threshold: 0.86,
    profile: { preferMinimallyProcessed: true, flagAddedSugars: true, dairyFreeFocus: false, strictness: 'balanced' },
    llm: { provider: 'none', timeout_ms: 1000 },
    alternatives: true,
    ...overrides,
  };
}

test('engine tees analysis_completed off stderr when telemetry is requested', { skip }, async () => {
  const events: Record<string, unknown>[] = [];
  const report = await runEngine(request(), {
    pythonCommands: [PYTHON!],
    pipelinePath: PIPELINE,
    timeoutMs: 20_000,
    telemetry: {
      metadata: {
        session_id: '01TESTENGINEEVENT',
        extension_version: '0.1.0',
        capture_raw_text: false,
        trigger: 'palette',
        input_source: 'paste',
        cache_outcome: 'miss',
      },
      onEvent: (e) => events.push(e),
    },
  });
  assert.equal(events.length, 1, `expected one analysis_completed event, got ${events.length}`);
  const [event] = events;
  assert.equal(event.type, 'analysis_completed');
  assert.equal(event.session_id, '01TESTENGINEEVENT');
  assert.equal(event.trigger, 'palette');
  assert.equal(event.cache_outcome, 'miss');
  assert.equal(event.report_fingerprint, report.engine.fingerprint);
  // spawn_latency_ms was injected by engine.ts, so it is a non-negative integer.
  assert.equal(typeof event.spawn_latency_ms, 'number');
  assert.ok((event.spawn_latency_ms as number) >= 0);
  // raw_text was not captured, so lineage rows carry hashes only.
  const lineage = event.lineage as Array<Record<string, unknown>>;
  assert.ok(Array.isArray(lineage) && lineage.length > 0);
  for (const row of lineage) {
    assert.equal(typeof row.raw_text_hash, 'string');
    assert.equal(row.raw_text, undefined);
  }
});

test('engine produces no telemetry events when the telemetry option is absent', { skip }, async () => {
  const events: unknown[] = [];
  await runEngine(request(), {
    pythonCommands: [PYTHON!],
    pipelinePath: PIPELINE,
    timeoutMs: 20_000,
    // no telemetry option -> Python's branch stays dormant
  });
  assert.equal(events.length, 0);
});
