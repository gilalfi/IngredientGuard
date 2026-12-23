import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { test } from 'node:test';
import { canonicalJson, isCacheable, pathSignature, ReportCache, reportCacheKey } from '../../extension/src/cache';
import { makeReport, row } from './fixtures';

const base = {
  request: { text: 'sugar, salt', threshold: 0.86, profile: { strictness: 'balanced', dairyFreeFocus: false }, dataset: '/d' },
  datasetSignature: 'd1',
  engineSignature: 'e1',
  hasApiKey: false,
};

test('canonical JSON ignores key order and undefined values', () => {
  assert.equal(canonicalJson({ b: 1, a: [2, { d: undefined, c: 3 }] }), canonicalJson({ a: [2, { c: 3 }], b: 1 }));
});

test('cache key is a stable SHA-256 that changes with text, profile, dataset or engine', () => {
  const key = reportCacheKey(base);
  assert.match(key, /^[0-9a-f]{64}$/);
  assert.equal(key, reportCacheKey(JSON.parse(JSON.stringify(base))));
  const variants = [
    { ...base, request: { ...base.request, text: 'sugar' } },
    { ...base, request: { ...base.request, profile: { strictness: 'strict', dairyFreeFocus: false } } },
    { ...base, datasetSignature: 'd2' },
    { ...base, engineSignature: 'e2' },
    { ...base, hasApiKey: true },
  ];
  for (const v of variants) {
    assert.notEqual(reportCacheKey(v), key);
  }
});

test('pathSignature tracks size/mtime of dataset files and ignores unrelated files', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'ig-cache-'));
  try {
    const file = path.join(dir, 'ingredients.json');
    fs.writeFileSync(file, '{"ingredients": []}');
    const before = pathSignature(dir);
    fs.writeFileSync(path.join(dir, 'notes.txt'), 'ignored');
    assert.equal(pathSignature(dir), before);
    fs.writeFileSync(file, '{"ingredients": [1]}');
    fs.utimesSync(file, new Date(), new Date(Date.now() + 5000));
    assert.notEqual(pathSignature(dir), before);
    assert.match(pathSignature(path.join(dir, 'missing.json')), /missing/);
    assert.equal(pathSignature(undefined), 'none');
  } finally {
    fs.rmSync(dir, { recursive: true, force: true });
  }
});

const report = makeReport('sugar', [row({ raw: 'sugar', start: 0, end: 5 })]);

test('LRU eviction and hit/miss accounting', async () => {
  const cache = new ReportCache(2);
  let runs = 0;
  const compute = async () => {
    runs += 1;
    return report;
  };
  assert.equal((await cache.getOrCompute('a', compute)).cached, false);
  assert.equal((await cache.getOrCompute('a', compute)).cached, true);
  await cache.getOrCompute('b', compute);
  cache.get('a'); // touch: b becomes least recently used
  await cache.getOrCompute('c', compute);
  assert.equal(cache.size, 2);
  assert.ok(cache.get('a') && !cache.get('b'));
  assert.equal(runs, 3);
  assert.deepEqual([cache.hits, cache.misses], [1, 3]);
});

test('identical concurrent requests share one engine run', async () => {
  const cache = new ReportCache();
  let runs = 0;
  const slow = () => new Promise<typeof report>((resolve) => setTimeout(() => { runs += 1; resolve(report); }, 20));
  const [a, b] = await Promise.all([cache.getOrCompute('k', slow), cache.getOrCompute('k', slow)]);
  assert.equal(runs, 1);
  assert.equal(a.report, b.report);
});

test('failed LLM results and errors are not cached', async () => {
  const cache = new ReportCache();
  const timedOut = { ...report, llm: { ...report.llm, status: 'timeout' as const } };
  assert.equal(isCacheable(timedOut), false);
  await cache.getOrCompute('t', async () => timedOut);
  assert.equal(cache.size, 0);
  await assert.rejects(cache.getOrCompute('e', async () => { throw new Error('boom'); }));
  assert.equal(cache.size, 0);
  assert.equal((await cache.getOrCompute('e', async () => report)).cached, false);
});

test('maxEntries 0 disables storage', async () => {
  const cache = new ReportCache(0);
  await cache.getOrCompute('a', async () => report);
  assert.equal(cache.size, 0);
});
