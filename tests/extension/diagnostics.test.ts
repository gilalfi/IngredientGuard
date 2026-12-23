import assert from 'node:assert/strict';
import { test } from 'node:test';
import { buildDiagnosticSpecs, rowAt } from '../../extension/src/diagnostics';
import { escapeMarkdown, hoverMarkdown } from '../../extension/src/hoverText';
import { makeReport, row } from './fixtures';

const TEXT = 'sugar, zorblax, shortening, E951, milk';
const report = makeReport(TEXT, [
  row({ path: '0', raw: 'sugar', start: 0, end: 5, entry: { type: 'ingredient', id: 'ig:sugar', name: 'sugar', category: 'sweetener', nova: 2, flags: ['added_sugar'], source: 's' } }),
  row({ path: '1', raw: 'zorblax', start: 7, end: 14, status: 'UNMATCHED', method: null, confidence: 0, candidates: [{ id: 'x', name: 'zorbax', alias: 'zorbax', score: 0.7, type: 'ingredient' }] }),
  row({ path: '2', raw: 'shortening', start: 16, end: 26, entry: { type: 'ingredient', id: 'ig:h', name: 'hydrogenated vegetable oil', category: 'fat_oil', nova: 4, flags: ['trans_fat'], source: 's' } }),
  row({ path: '3', raw: 'E951', start: 28, end: 32, entry: { type: 'additive', id: 'E951', name: 'aspartame', category: 'additive', nova: 4, flags: [], source: 's', risk: 'high', function: 'sweetener' } }),
  row({ path: '4', raw: 'milk', start: 34, end: 38, entry: { type: 'ingredient', id: 'ig:milk', name: 'milk', category: 'dairy', nova: 1, flags: ['dairy'], source: 's' } }),
]);

test('diagnostic specs cover unmatched, trans fat, high-risk additives and profile flags', () => {
  const specs = buildDiagnosticSpecs(report, { flagAddedSugars: true, dairyFreeFocus: true });
  const codes = specs.map((s) => s.code).sort();
  assert.deepEqual(codes, ['added-sugar', 'additive-high', 'dairy', 'trans-fat', 'unmatched']);
  const unmatched = specs.find((s) => s.code === 'unmatched')!;
  assert.equal(TEXT.slice(unmatched.start, unmatched.end), 'zorblax');
  assert.match(unmatched.message, /not applied/);
});

test('profile toggles suppress sugar and dairy diagnostics', () => {
  const codes = buildDiagnosticSpecs(report, { flagAddedSugars: false, dairyFreeFocus: false }).map((s) => s.code);
  assert.ok(!codes.includes('added-sugar'));
  assert.ok(!codes.includes('dairy'));
});

test('container rows are never diagnosed and parser warnings are surfaced', () => {
  const r = makeReport('x (a, b', [row({ raw: 'x (a, b', start: 0, end: 7, role: 'group', status: 'GROUP', scored: false })], {
    warnings: ['Unclosed bracket'],
  });
  const specs = buildDiagnosticSpecs(r, { flagAddedSugars: true, dairyFreeFocus: false });
  assert.deepEqual(specs.map((s) => s.code), ['parse-warning']);
});

test('rowAt picks the deepest containing row', () => {
  const r = makeReport('choc (sugar)', [
    row({ path: '0', raw: 'choc (sugar)', start: 0, end: 12, role: 'group', status: 'GROUP', scored: false }),
    row({ path: '0.0', raw: 'sugar', start: 6, end: 11, depth: 1 }),
  ]);
  assert.equal(rowAt(r, 7)?.path, '0.0');
  assert.equal(rowAt(r, 2)?.path, '0');
  assert.equal(rowAt(r, 40), undefined);
});

test('hover text escapes markdown and explains UNMATCHED', () => {
  assert.equal(escapeMarkdown('a*b_[c]'), 'a\\*b\\_\\[c\\]');
  const md = hoverMarkdown(report.ingredients[1]);
  assert.match(md, /UNMATCHED/);
  assert.match(md, /not\*\* guessed/);
  const matched = hoverMarkdown(report.ingredients[3]);
  assert.match(matched, /aspartame/);
  assert.match(matched, /concern tier: high/);
});
