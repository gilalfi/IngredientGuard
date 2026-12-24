import { describe, expect, it } from 'vitest';
import { readFileSync, existsSync } from 'node:fs';
import { join } from 'node:path';

// The sync script copies pipeline Hebrew locale tables into
// src/lib/i18n/locale-tables/. We assert that after `pretest` (which runs
// `npm run sync-locale-tables`) the destination matches the pipeline
// source byte-for-byte, so the frontend can't silently drift from the
// scoring engine's view of Hebrew.

const APP_ROOT = join(__dirname, '..', '..');
const REPO_ROOT = join(APP_ROOT, '..', '..');
const PIPELINE_HE = join(REPO_ROOT, 'pipeline', 'ingredientguard', 'locale_tables', 'he.json');
const SYNCED_HE = join(APP_ROOT, 'src', 'lib', 'i18n', 'locale-tables', 'he.json');

describe('locale-table sync', () => {
  it('pretest ran: destination exists', () => {
    expect(existsSync(SYNCED_HE)).toBe(true);
  });

  it('synced Hebrew table equals the pipeline source byte-for-byte', () => {
    const src = readFileSync(PIPELINE_HE);
    const dst = readFileSync(SYNCED_HE);
    expect(dst.equals(src)).toBe(true);
  });

  it('synced JSON parses and carries the expected metadata', () => {
    const parsed = JSON.parse(readFileSync(SYNCED_HE, 'utf-8'));
    expect(parsed.name).toBe('Hebrew');
    expect(Array.isArray(parsed.label_prefixes)).toBe(true);
    expect(parsed.label_prefixes).toContain('רכיבים');
  });
});
