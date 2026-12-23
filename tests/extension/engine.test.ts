// Integration tests: spawn the real Python engine through the same code path the extension uses.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import * as path from 'node:path';
import { test } from 'node:test';
import { defaultPythonCommands, EngineError, EngineRequest, runEngine } from '../../extension/src/engine';

// Compiled to extension/out-test/tests/extension -> repo root is four levels up.
const ROOT = path.resolve(__dirname, '..', '..', '..', '..');
const PIPELINE = path.join(ROOT, 'pipeline');
const DATASET = path.join(ROOT, 'data', 'samples');

function findPython(): string | undefined {
  const candidates = process.env.INGREDIENTGUARD_TEST_PYTHON ? [process.env.INGREDIENTGUARD_TEST_PYTHON] : defaultPythonCommands('');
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
    text: 'Ingredients: whole grain oats (48%), sugar, palm oil, emulsifier: soy lecithin, zorblax.',
    dataset: DATASET,
    threshold: 0.86,
    profile: { preferMinimallyProcessed: true, flagAddedSugars: true, dairyFreeFocus: false, strictness: 'balanced' },
    llm: { provider: 'none', timeout_ms: 1000 },
    alternatives: true,
    ...overrides,
  };
}

test('engine returns a complete report', { skip }, async () => {
  const report = await runEngine(request(), { pythonCommands: [PYTHON!], pipelinePath: PIPELINE, timeoutMs: 30000 });
  assert.ok(report.score >= 0 && report.score <= 100);
  assert.match(report.grade, /^[A-E]$/);
  assert.equal(report.summary.unmatched, 1);
  const unmatched = report.ingredients.find((r) => r.status === 'UNMATCHED')!;
  assert.equal(report.input.text.slice(unmatched.start, unmatched.end), 'zorblax');
  assert.equal(report.llm.status, 'disabled');
});

test('engine output is deterministic across runs', { skip }, async () => {
  const opts = { pythonCommands: [PYTHON!], pipelinePath: PIPELINE, timeoutMs: 30000 };
  const [a, b] = await Promise.all([runEngine(request(), opts), runEngine(request(), opts)]);
  assert.deepEqual(a, b);
});

test('engine errors surface as EngineError with hints', { skip }, async () => {
  await assert.rejects(
    runEngine(request({ text: 'May contain nuts.' }), { pythonCommands: [PYTHON!], pipelinePath: PIPELINE, timeoutMs: 30000 }),
    (err: unknown) => err instanceof EngineError && err.kind === 'engine' && err.errorType === 'InputError',
  );
  await assert.rejects(
    runEngine(request({ dataset: path.join(ROOT, 'missing-dataset') }), { pythonCommands: [PYTHON!], pipelinePath: PIPELINE, timeoutMs: 30000 }),
    (err: unknown) => err instanceof EngineError && err.errorType === 'DatasetError' && !!err.hint,
  );
});

test('unreachable LLM endpoint degrades without failing the analysis', { skip }, async () => {
  const report = await runEngine(
    request({ llm: { provider: 'ollama', endpoint: 'http://127.0.0.1:9', model: 'x', timeout_ms: 800 } }),
    { pythonCommands: [PYTHON!], pipelinePath: PIPELINE, timeoutMs: 30000 },
  );
  assert.ok(['error', 'timeout'].includes(report.llm.status));
  assert.ok(report.score >= 0);
});

test('missing interpreter and wrong pipeline path are reported clearly', async () => {
  await assert.rejects(
    runEngine(request(), { pythonCommands: ['definitely-not-python-xyz'], pipelinePath: PIPELINE, timeoutMs: 5000 }),
    (err: unknown) => err instanceof EngineError && err.kind === 'python-not-found',
  );
  if (PYTHON) {
    await assert.rejects(
      runEngine(request(), { pythonCommands: [PYTHON], pipelinePath: path.join(ROOT, 'nowhere'), timeoutMs: 30000 }),
      (err: unknown) => err instanceof EngineError && err.kind === 'bad-output' && /pipelinePath/.test(err.hint ?? ''),
    );
  }
});

test('defaultPythonCommands respects the setting and platform', () => {
  assert.deepEqual(defaultPythonCommands('/opt/py'), ['/opt/py']);
  assert.deepEqual(defaultPythonCommands('', 'linux'), ['python3', 'python']);
  assert.deepEqual(defaultPythonCommands('', 'win32'), ['python', 'py']);
});

test('engine reports the sugar/fat dominance alert and Hebrew locale', { skip }, async () => {
  const opts = { pythonCommands: [PYTHON!], pipelinePath: PIPELINE, timeoutMs: 30000 };
  const english = await runEngine(request({ text: 'sugar, palm oil, citric acid' }), opts);
  assert.equal(english.alerts?.[0]?.id, 'sugar_fat_dominant');
  assert.ok(english.score < 50);
  const hebrew = await runEngine(request({ text: 'סוכר, שמן דקלים, מלח', locale: 'auto' }), opts);
  assert.deepEqual(hebrew.settings.locales, ['en', 'he']);
  assert.equal(hebrew.summary.unmatched, 0);
});

test('Hebrew fixture: engine + webview render RTL metadata, alert badge and full matches', { skip }, async () => {
  const fs = await import('node:fs');
  const { renderReport } = await import('../../extension/src/report');
  const file = path.join(DATASET, 'products', 'hebrew-hazelnut-cocoa-spread.ingredients');
  const text = fs.readFileSync(file, 'utf8');
  const report = await runEngine(request({ text, source: 'ingredients-file', locale: 'auto' }), {
    pythonCommands: [PYTHON!], pipelinePath: PIPELINE, timeoutMs: 30000,
  });
  assert.equal(report.input.direction, 'rtl');
  assert.deepEqual(report.settings.locales, ['en', 'he']);
  assert.equal(report.summary.unmatched, 0);
  assert.equal(report.alerts?.[0]?.id, 'sugar_fat_dominant');
  for (const row of report.ingredients) {
    assert.equal(report.input.text.slice(row.start, row.end), row.raw); // BMP-only text: code points == UTF-16
  }
  const html = renderReport(report, { nonce: 'n', cspSource: 'x' });
  assert.match(html, /<table data-direction="rtl">/);
  assert.match(html, /<td class="name" dir="auto">סוכר/);
  assert.match(html, /class="alert high" data-id="sugar_fat_dominant"/);
  assert.match(html, /label language: en\+he \(RTL\)/);
  assert.match(html, /padding-inline-start/);
});
