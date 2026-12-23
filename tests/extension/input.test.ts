import assert from 'node:assert/strict';
import { test } from 'node:test';
import {
  codePointToUtf16,
  decodeJsonString,
  extractFromDocument,
  extractFromJson,
  extractFromMarkdown,
  toDocumentOffset,
} from '../../extension/src/input';

test('.ingredients files use the whole document', () => {
  const input = extractFromDocument('/x/cola.ingredients', 'ingredients', 'water, sugar');
  assert.equal(input?.text, 'water, sugar');
  assert.equal(input?.baseOffset, 0);
  assert.equal(extractFromDocument('/x/empty.ingredients', 'ingredients', '   '), undefined);
});

test('JSON: locates ingredients_text and maps offsets 1:1 without escapes', () => {
  const doc = '{\n  "product_name": "Bar",\n  "categories": "cookies",\n  "ingredients_text": "oats, honey"\n}';
  const input = extractFromJson(doc)!;
  assert.equal(input.text, 'oats, honey');
  assert.equal(input.offsetMap, undefined);
  assert.equal(doc.slice(toDocumentOffset(input, 6), toDocumentOffset(input, 11)), 'honey');
  assert.deepEqual(input.product, { name: 'Bar', category: 'cookies', barcode: undefined });
});

test('JSON: escaped characters keep exact source positions', () => {
  const doc = '{"ingredients_text": "cr\\u00e8me \\"fra\\u00eeche\\", salt"}';
  const input = extractFromJson(doc)!;
  assert.equal(input.text, 'crème "fraîche", salt');
  const start = input.text.indexOf('salt');
  assert.equal(doc.slice(toDocumentOffset(input, start), toDocumentOffset(input, start + 4)), 'salt');
  assert.equal(doc.slice(toDocumentOffset(input, 0), toDocumentOffset(input, 5)), 'cr\\u00e8me');
});

test('JSON: prefers ingredients_text_en and OFF product wrapper', () => {
  const doc = JSON.stringify({ product: { product_name: 'P', ingredients_text: 'fr text', ingredients_text_en: 'en text', categories_tags: ['en:spreads'] } });
  const input = extractFromJson(doc)!;
  assert.equal(input.text, 'en text');
  assert.equal(input.product?.category, 'en:spreads');
});

test('JSON: ingredient arrays are analyzable but not mappable', () => {
  const input = extractFromJson('{"ingredients": ["oats", {"text": "salt"}]}')!;
  assert.equal(input.text, 'oats, salt');
  assert.equal(input.mappable, false);
});

test('JSON: unrelated or malformed documents return undefined', () => {
  assert.equal(extractFromJson('{"name": "package", "version": "1.0.0"}'), undefined);
  assert.equal(extractFromJson('{"ingredients_text": "unterminated'), undefined);
  assert.equal(decodeJsonString('bad \\x escape"', 0), undefined);
});

test('Markdown: fenced block and Ingredients line', () => {
  const md = '# Bar\n\n```ingredients\noats, honey\n```\n';
  const input = extractFromMarkdown(md)!;
  assert.equal(input.text, 'oats, honey');
  assert.equal(md.slice(input.baseOffset, input.baseOffset + 4), 'oats');
  const line = 'Intro\n**Ingredients:** sugar, salt\n';
  const lineInput = extractFromMarkdown(line)!;
  assert.equal(lineInput.text, 'sugar, salt');
  assert.equal(line.slice(lineInput.baseOffset, lineInput.baseOffset + 5), 'sugar');
  assert.equal(extractFromMarkdown('# Nothing'), undefined);
});

test('code point to UTF-16 conversion handles astral characters', () => {
  const text = '🍓 strawberry';
  assert.equal(codePointToUtf16(text, 1), 2);
  assert.equal(codePointToUtf16(text, 2), 3);
  assert.equal(codePointToUtf16('abc', 2), 2);
});
