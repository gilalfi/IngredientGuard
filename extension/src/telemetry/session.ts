// Session identifier: 26-char Crockford base32 ULID.
// Mirrors `pipeline/ingredientguard/telemetry/ids.py` so IDs generated on
// either side of the TS/Python boundary can appear in the same column.

import { randomBytes } from 'crypto';

const ALPHABET = '0123456789ABCDEFGHJKMNPQRSTVWXYZ';

export function newUlid(nowMs: number = Date.now()): string {
  if (!Number.isFinite(nowMs) || nowMs < 0 || nowMs >= 2 ** 48) {
    throw new Error('ULID timestamp out of range');
  }
  const randBytes = randomBytes(10); // 80 random bits
  let value = BigInt(Math.trunc(nowMs)) << 80n;
  for (let i = 0; i < 10; i += 1) {
    value |= BigInt(randBytes[i]) << BigInt((9 - i) * 8);
  }
  const chars: string[] = new Array(26);
  for (let i = 25; i >= 0; i -= 1) {
    chars[i] = ALPHABET[Number(value & 0x1fn)];
    value >>= 5n;
  }
  return chars.join('');
}
