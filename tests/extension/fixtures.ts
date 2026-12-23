import type { IngredientRow, Report } from '../../extension/src/types';

export function row(partial: Partial<IngredientRow> & Pick<IngredientRow, 'raw' | 'start' | 'end'>): IngredientRow {
  return {
    path: '0',
    parent: null,
    depth: 0,
    role: 'leaf',
    normalized: partial.raw.toLowerCase(),
    percent: null,
    e_number: null,
    detail: null,
    status: 'MATCHED',
    scored: true,
    weight: 0.5,
    method: 'exact',
    confidence: 1,
    matched_alias: null,
    entry: null,
    candidates: [],
    ...partial,
  };
}

export function makeReport(text: string, rows: IngredientRow[], overrides: Partial<Report> = {}): Report {
  return {
    schema_version: 1,
    engine: { name: 'ingredientguard', version: '0.1.0', dataset_version: 'test', fingerprint: 'abc' },
    input: { source: 'text', text, name: null, category: null, barcode: null },
    settings: { threshold: 0.86, profile: { strictness: 'balanced' } },
    score: 50,
    grade: 'C',
    summary: {
      total: rows.length, matched: rows.length, fuzzy: 0, unmatched: 0, coverage: 1, additives: 0,
      additive_codes: [], processed: 0, ultra_processed: 0, nova_estimate: 2, added_sugar_sources: 0, flags: [],
    },
    breakdown: [],
    ingredients: rows,
    statements: [],
    warnings: [],
    notes: [],
    alternatives: { tips: [], products: [] },
    llm: { status: 'disabled', advisory: true, provider: 'none', endpoint: null, model: null, explanation: null, suggestions: [], errors: [] },
    ...overrides,
  };
}
