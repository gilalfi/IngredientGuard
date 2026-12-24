import type { Report } from '../../src/lib/api/types';

// Representative report payload for unit tests. Shape mirrors the engine's
// JSON exactly; values are hand-chosen to exercise matched / unmatched
// lineage rows, cap-reached breakdown, and an alert.
export const SAMPLE_REPORT: Report = {
  schema_version: 1,
  engine: {
    name: 'ingredientguard',
    version: '0.1.0',
    dataset_version: 'sample-test+abc123',
    fingerprint: 'abcdef01234567890abcdef01234567890abcdef01234567890abcdef0123456',
  },
  input: {
    source: 'paste',
    text: 'sugar, palm oil, salt',
    direction: 'ltr',
    name: null,
    category: null,
    barcode: null,
  },
  settings: { threshold: 0.86, profile: { strictness: 'balanced' }, locales: ['en'] },
  score: 32,
  grade: 'E',
  alerts: [
    {
      id: 'sugar_fat_dominant',
      level: 'high',
      message: 'Short list dominated by added sugar and refined/palm fat: ~58%.',
    },
  ],
  summary: {
    total: 3,
    matched: 3,
    fuzzy: 0,
    unmatched: 0,
    coverage: 1.0,
    additives: 0,
    nova_estimate: 4,
    flags: ['added_sugar', 'palm_oil'],
  },
  breakdown: [
    {
      key: 'added_sugars',
      label: 'Added sugars',
      points: -25,
      max: 25,
      enabled: true,
      note: null,
      reasons: [{ path: '1', ingredient: 'sugar', points: -25, detail: 'cap reached' }],
    },
    {
      key: 'dairy',
      label: 'Dairy (profile)',
      points: 0,
      max: 30,
      enabled: false,
      note: 'disabled by profile',
      reasons: [],
    },
  ],
  ingredients: [
    {
      path: '1', parent: null, depth: 0, role: 'leaf',
      raw: 'sugar', normalized: 'sugar', start: 0, end: 5,
      percent: null, e_number: null, detail: null, conjunction: false,
      scored: true, weight: 0.5, status: 'MATCHED', method: 'exact', confidence: 1,
      matched_alias: 'sugar',
      entry: {
        id: 'ig:sugar', name: 'sugar', category: 'sweetener',
        nova: 2, flags: ['added_sugar'], source: 'curated',
      },
      candidates: [],
    },
    {
      path: '2', parent: null, depth: 0, role: 'leaf',
      raw: 'palm oil', normalized: 'palm oil', start: 7, end: 15,
      percent: null, e_number: null, detail: null, conjunction: false,
      scored: true, weight: 0.3, status: 'MATCHED', method: 'exact', confidence: 1,
      matched_alias: 'palm oil',
      entry: {
        id: 'ig:palm-oil', name: 'palm oil', category: 'fat_oil',
        nova: 2, flags: ['palm_oil', 'refined_oil'], source: 'curated',
      },
      candidates: [],
    },
    {
      path: '3', parent: null, depth: 0, role: 'leaf',
      raw: 'zorblax', normalized: 'zorblax', start: 17, end: 24,
      percent: null, e_number: null, detail: null, conjunction: false,
      scored: true, weight: 0.2, status: 'UNMATCHED', method: null, confidence: null,
      matched_alias: null, entry: null,
      candidates: [{ id: 'ig:borax', name: 'borax', score: 0.44 }],
    },
  ],
  statements: ['May contain traces of nuts.'],
  warnings: [],
  notes: ['Low dataset coverage can reduce reliability.'],
};

export const HEBREW_REPORT: Report = {
  ...SAMPLE_REPORT,
  input: { ...SAMPLE_REPORT.input, direction: 'rtl' },
  settings: { ...SAMPLE_REPORT.settings, locales: ['en', 'he'] },
};
