// Last-N analysis reports persisted in IndexedDB.
//
// Zero runtime deps — a hand-rolled Promise wrapper around the native
// IndexedDB API. The store is per-origin and per-user by browser design;
// nothing is sent off-device. A visible "Clear history" action gives the
// user control (wiring lands in `+page.svelte`).
//
// Record shape: the full engine report is kept so a returning user can
// reopen a prior analysis, plus a handful of denormalised fields for the
// list view (keeps the renderer off the big blob). `fingerprint` is the
// engine's deterministic report_fingerprint and is the key — re-analyzing
// the same (text, dataset, settings) upserts in place.

import type { Direction, Report } from '$lib/api/types';

export const DB_NAME = 'ingredientguard';
export const DB_VERSION = 1;
export const STORE = 'reports';
export const DEFAULT_CAP = 20;

export interface HistoryRecord {
  fingerprint: string;
  occurred_at: string; // ISO-8601, used as the sort key
  score: number;
  grade: string;
  input_text: string;
  direction: Direction;
  report: Report;
}

export function toRecord(report: Report, occurred_at: string = new Date().toISOString()): HistoryRecord {
  return {
    fingerprint: report.engine.fingerprint,
    occurred_at,
    score: report.score,
    grade: report.grade,
    input_text: report.input.text,
    direction: report.input.direction,
    report,
  };
}

function reqAsPromise<T>(req: IDBRequest<T>): Promise<T> {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const open = indexedDB.open(DB_NAME, DB_VERSION);
    open.onupgradeneeded = () => {
      const db = open.result;
      if (!db.objectStoreNames.contains(STORE)) {
        const store = db.createObjectStore(STORE, { keyPath: 'fingerprint' });
        store.createIndex('occurred_at', 'occurred_at', { unique: false });
      }
    };
    open.onsuccess = () => resolve(open.result);
    open.onerror = () => reject(open.error);
    open.onblocked = () => reject(new Error('indexeddb open blocked'));
  });
}

export function isSupported(): boolean {
  return typeof indexedDB !== 'undefined';
}

/** Insert or replace a history record. Enforces the cap atomically. */
export async function putRecord(record: HistoryRecord, cap: number = DEFAULT_CAP): Promise<void> {
  if (!isSupported()) return;
  const db = await openDb();
  try {
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction(STORE, 'readwrite');
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
      tx.onabort = () => reject(tx.error);
      tx.objectStore(STORE).put(record);
    });
    await pruneTo(cap, db);
  } finally {
    db.close();
  }
}

/** All records, newest first. */
export async function listRecords(limit?: number): Promise<HistoryRecord[]> {
  if (!isSupported()) return [];
  const db = await openDb();
  try {
    const records = await new Promise<HistoryRecord[]>((resolve, reject) => {
      const out: HistoryRecord[] = [];
      const tx = db.transaction(STORE, 'readonly');
      const index = tx.objectStore(STORE).index('occurred_at');
      const req = index.openCursor(null, 'prev');
      req.onsuccess = () => {
        const cursor = req.result;
        if (!cursor || (limit !== undefined && out.length >= limit)) {
          resolve(out);
          return;
        }
        out.push(cursor.value as HistoryRecord);
        cursor.continue();
      };
      req.onerror = () => reject(req.error);
    });
    return records;
  } finally {
    db.close();
  }
}

export async function getRecord(fingerprint: string): Promise<HistoryRecord | undefined> {
  if (!isSupported()) return undefined;
  const db = await openDb();
  try {
    const tx = db.transaction(STORE, 'readonly');
    return await reqAsPromise(tx.objectStore(STORE).get(fingerprint) as IDBRequest<HistoryRecord | undefined>);
  } finally {
    db.close();
  }
}

export async function clearAll(): Promise<void> {
  if (!isSupported()) return;
  const db = await openDb();
  try {
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction(STORE, 'readwrite');
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
      tx.objectStore(STORE).clear();
    });
  } finally {
    db.close();
  }
}

/** Delete the oldest records so the store size is at most `cap`. */
export async function pruneTo(cap: number, existingDb?: IDBDatabase): Promise<void> {
  if (!isSupported()) return;
  if (cap < 0) return;
  const db = existingDb ?? (await openDb());
  const owns = !existingDb;
  try {
    await new Promise<void>((resolve, reject) => {
      const tx = db.transaction(STORE, 'readwrite');
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error);
      const store = tx.objectStore(STORE);
      const countReq = store.count();
      countReq.onsuccess = () => {
        const count = countReq.result;
        const overflow = count - cap;
        if (overflow <= 0) return;
        let deleted = 0;
        // Walk the occurred_at index ascending; delete until we've trimmed
        // `overflow` oldest records.
        const cursorReq = store.index('occurred_at').openCursor(null, 'next');
        cursorReq.onsuccess = () => {
          const cursor = cursorReq.result;
          if (!cursor || deleted >= overflow) return;
          cursor.delete();
          deleted += 1;
          cursor.continue();
        };
      };
    });
  } finally {
    if (owns) db.close();
  }
}

export async function countRecords(): Promise<number> {
  if (!isSupported()) return 0;
  const db = await openDb();
  try {
    const tx = db.transaction(STORE, 'readonly');
    return await reqAsPromise(tx.objectStore(STORE).count());
  } finally {
    db.close();
  }
}
