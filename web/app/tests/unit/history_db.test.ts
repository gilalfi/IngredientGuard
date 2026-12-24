import { beforeEach, describe, expect, it } from 'vitest';
import {
  DB_NAME,
  DEFAULT_CAP,
  clearAll,
  countRecords,
  getRecord,
  listRecords,
  putRecord,
  toRecord,
  type HistoryRecord,
} from '../../src/lib/history/db';
import { SAMPLE_REPORT } from '../fixtures/report';

function makeRecord(fingerprint: string, when: string, overrides: Partial<HistoryRecord> = {}): HistoryRecord {
  return {
    ...toRecord({ ...SAMPLE_REPORT, engine: { ...SAMPLE_REPORT.engine, fingerprint } }, when),
    ...overrides,
  };
}

async function wipeDb(): Promise<void> {
  await new Promise<void>((resolve, reject) => {
    const req = indexedDB.deleteDatabase(DB_NAME);
    req.onsuccess = () => resolve();
    req.onerror = () => reject(req.error);
    req.onblocked = () => resolve(); // fake-indexeddb emits this on first call
  });
}

beforeEach(async () => {
  await wipeDb();
});

describe('IndexedDB history store', () => {
  it('putRecord + getRecord round-trip by fingerprint', async () => {
    const rec = makeRecord('fp-a', '2026-12-01T00:00:00.000Z');
    await putRecord(rec);
    const back = await getRecord('fp-a');
    expect(back?.fingerprint).toBe('fp-a');
    expect(back?.score).toBe(rec.score);
    expect(back?.report.engine.fingerprint).toBe('fp-a');
  });

  it('listRecords returns newest first', async () => {
    await putRecord(makeRecord('fp-a', '2026-12-01T00:00:00.000Z'));
    await putRecord(makeRecord('fp-b', '2026-12-05T00:00:00.000Z'));
    await putRecord(makeRecord('fp-c', '2026-12-03T00:00:00.000Z'));
    const rows = await listRecords();
    expect(rows.map((r) => r.fingerprint)).toEqual(['fp-b', 'fp-c', 'fp-a']);
  });

  it('listRecords respects the limit', async () => {
    await putRecord(makeRecord('fp-a', '2026-12-01T00:00:00.000Z'));
    await putRecord(makeRecord('fp-b', '2026-12-02T00:00:00.000Z'));
    await putRecord(makeRecord('fp-c', '2026-12-03T00:00:00.000Z'));
    const rows = await listRecords(2);
    expect(rows.map((r) => r.fingerprint)).toEqual(['fp-c', 'fp-b']);
  });

  it('upserts in place on a repeated fingerprint (no duplicate rows)', async () => {
    await putRecord(makeRecord('fp-a', '2026-12-01T00:00:00.000Z', { score: 10 }));
    await putRecord(makeRecord('fp-a', '2026-12-02T00:00:00.000Z', { score: 55 }));
    const rows = await listRecords();
    expect(rows).toHaveLength(1);
    expect(rows[0].score).toBe(55);
    expect(rows[0].occurred_at).toBe('2026-12-02T00:00:00.000Z');
  });

  it('enforces the cap: oldest records are pruned on put', async () => {
    // Fill above the cap we will enforce in one shot.
    for (let i = 0; i < 6; i += 1) {
      await putRecord(makeRecord(`fp-${i}`, `2026-12-0${i + 1}T00:00:00.000Z`), 4);
    }
    const rows = await listRecords();
    expect(rows).toHaveLength(4);
    // Oldest two dropped: fp-0, fp-1 gone; fp-5 newest.
    expect(rows.map((r) => r.fingerprint)).toEqual(['fp-5', 'fp-4', 'fp-3', 'fp-2']);
  });

  it('clearAll wipes the store but leaves it usable', async () => {
    await putRecord(makeRecord('fp-a', '2026-12-01T00:00:00.000Z'));
    await clearAll();
    expect(await countRecords()).toBe(0);
    await putRecord(makeRecord('fp-b', '2026-12-02T00:00:00.000Z'));
    expect(await countRecords()).toBe(1);
  });

  it('DEFAULT_CAP is a non-trivial positive integer', () => {
    // Guard against an accidental 0 regression that would wipe every put.
    expect(DEFAULT_CAP).toBeGreaterThan(0);
    expect(Number.isInteger(DEFAULT_CAP)).toBe(true);
  });
});
