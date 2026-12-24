import assert from 'node:assert/strict';
import { test } from 'node:test';
import { newUlid } from '../../extension/src/telemetry/session';

const ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';

test('newUlid: 26 characters of Crockford base32', () => {
  const ulid = newUlid();
  assert.equal(ulid.length, 26);
  for (const ch of ulid) {
    assert.ok(ALPHABET.includes(ch), `unexpected char ${ch}`);
  }
});

test('newUlid: different timestamps yield lexicographically ordered IDs', () => {
  const earlier = newUlid(1_700_000_000_000);
  const later = newUlid(1_700_000_000_001);
  assert.ok(earlier < later, `${earlier} should sort before ${later}`);
});

test('newUlid: rejects out-of-range timestamps', () => {
  assert.throws(() => newUlid(-1));
  assert.throws(() => newUlid(2 ** 48));
});

test('newUlid: unique across calls at the same millisecond (random tail)', () => {
  const stamp = 1_700_000_000_000;
  const a = newUlid(stamp);
  const b = newUlid(stamp);
  assert.notEqual(a, b);
  assert.equal(a.slice(0, 10), b.slice(0, 10)); // time prefix matches
});
