import assert from 'node:assert/strict';
import { test } from 'node:test';
import { escapeHtml, renderReport } from '../../extension/src/report';
import { makeReport, row } from './fixtures';

const opts = { nonce: 'N0NCE', cspSource: 'vscode-resource:' };

test('escapeHtml neutralizes markup', () => {
  assert.equal(escapeHtml('<img src=x onerror="a">&\''), '&lt;img src=x onerror=&quot;a&quot;&gt;&amp;&#39;');
});

test('rendered report escapes label text and product names (no injection)', () => {
  const evil = '<script>alert(1)</script>';
  const report = makeReport(evil, [row({ raw: evil, start: 0, end: evil.length, status: 'UNMATCHED', entry: null })], {
    input: { source: 'text', text: evil, name: evil, category: null, barcode: null },
  });
  const html = renderReport(report, opts);
  assert.ok(!html.includes('<script>alert(1)</script>'));
  assert.ok(html.includes('&lt;script&gt;alert(1)&lt;/script&gt;'));
  assert.equal((html.match(/<script/g) ?? []).length, 1, 'only the nonce-protected script tag');
});

test('CSP is strict and uses the nonce', () => {
  const html = renderReport(makeReport('sugar', [row({ raw: 'sugar', start: 0, end: 5 })]), opts);
  assert.match(html, /default-src 'none'/);
  assert.match(html, /script-src 'nonce-N0NCE'/);
  assert.ok(!html.includes('unsafe-inline'));
  assert.ok(!/\sstyle="/.test(html), 'no inline style attributes (blocked by CSP)');
});

test('grade, breakdown, LLM advisory label and alternatives are rendered', () => {
  const report = makeReport('sugar', [row({ raw: 'sugar', start: 0, end: 5 })], {
    grade: 'D',
    score: 41,
    breakdown: [{ key: 'added_sugars', label: 'Added sugars', points: -12.5, max: 25, enabled: true, note: null, reasons: [{ path: '0', ingredient: 'sugar', points: -12.5, detail: 'added sugar' }] }],
    alternatives: { tips: [{ id: 't', tip: 'Choose unsweetened.' }], products: [{ name: 'Oat Bar', category: 'bar', file: 'x.json', score: 88, grade: 'A' }] },
    llm: { status: 'ok', advisory: true, provider: 'ollama', endpoint: 'http://localhost:11434', model: 'llama3.2', explanation: 'Mostly sugar.', suggestions: [], errors: [] },
  });
  const html = renderReport(report, opts);
  assert.match(html, /class="grade g-D"/);
  assert.match(html, /41\/100/);
  assert.match(html, /data-width="50\.0"/);
  assert.match(html, /advisory only, does not affect the score/);
  assert.match(html, /Oat Bar/);
  assert.match(html, /Choose unsweetened\./);
});

test('alert badges are rendered and escaped; label text supports RTL', () => {
  const report = makeReport('סוכר', [row({ raw: 'סוכר', start: 0, end: 4 })], {
    alerts: [{ id: 'sugar_fat_dominant', level: 'high', message: 'Short list <b>dominated</b> by added sugar' }],
    settings: { threshold: 0.86, profile: { strictness: 'balanced' }, locales: ['en', 'he'] },
  });
  const html = renderReport(report, opts);
  assert.match(html, /class="alert high" data-id="sugar_fat_dominant"/);
  assert.match(html, /&lt;b&gt;dominated&lt;\/b&gt;/);
  assert.match(html, /<td class="name" dir="auto">סוכר/);
  assert.match(html, /label language: en\+he/);
});

test('LTR reports keep data-direction="ltr" and no RTL label', () => {
  const html = renderReport(makeReport('sugar', [row({ raw: 'sugar', start: 0, end: 5 })]), opts);
  assert.match(html, /<table data-direction="ltr">/);
  assert.ok(!html.includes('(RTL)'));
});
