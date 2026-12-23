// Mirror of the engine's report JSON (pipeline/ingredientguard/analyze.py, schema_version 1).

export type MatchStatus = 'MATCHED' | 'FUZZY' | 'UNMATCHED' | 'GROUP' | 'CLASS';

export interface DatasetEntry {
  type: 'ingredient' | 'additive';
  id: string;
  name: string;
  category: string;
  nova: number;
  flags: string[];
  source: string;
  risk?: 'low' | 'unrated' | 'moderate' | 'high';
  function?: string;
}

export interface Candidate {
  id: string;
  name: string;
  alias: string;
  score: number;
  type: string;
}

export interface IngredientRow {
  path: string;
  parent: string | null;
  depth: number;
  role: 'leaf' | 'group' | 'class';
  raw: string;
  normalized: string;
  /** Code-point offsets into `input.text` (Python string indices). */
  start: number;
  end: number;
  percent: number | null;
  e_number: string | null;
  detail: string | null;
  /** True when the parser split "A and B" into paired children. */
  conjunction?: boolean;
  status: MatchStatus;
  scored: boolean;
  weight: number | null;
  method: string | null;
  confidence: number | null;
  matched_alias: string | null;
  entry: DatasetEntry | null;
  candidates: Candidate[];
}

export interface Reason {
  path: string | null;
  ingredient: string | null;
  points: number;
  detail: string;
}

export interface BreakdownComponent {
  key: string;
  label: string;
  points: number;
  max: number;
  enabled: boolean;
  note: string | null;
  reasons: Reason[];
}

export interface LlmResult {
  status: 'disabled' | 'ok' | 'partial' | 'timeout' | 'error';
  advisory: true;
  provider: string;
  endpoint: string | null;
  model: string | null;
  explanation: string | null;
  suggestions: { raw: string; candidate_id: string | null; candidate_name: string | null; reason: string; applied: false }[];
  errors: string[];
}

export interface Report {
  schema_version: number;
  engine: { name: string; version: string; dataset_version: string; fingerprint: string };
  input: {
    source: string;
    text: string;
    /** Base direction of the label text (first strong character). */
    direction?: 'ltr' | 'rtl';
    name: string | null;
    category: string | null;
    barcode: string | null;
  };
  settings: { threshold: number; profile: Record<string, unknown>; locales?: string[] };
  score: number;
  grade: 'A' | 'B' | 'C' | 'D' | 'E';
  /** Pattern badges (e.g. sugar_fat_dominant). Derived deterministically; already reflected in the score. */
  alerts?: Alert[];
  summary: {
    total: number;
    matched: number;
    fuzzy: number;
    unmatched: number;
    coverage: number;
    additives: number;
    additive_codes: string[];
    processed: number;
    ultra_processed: number;
    nova_estimate: number | null;
    added_sugar_sources: number;
    flags: string[];
  };
  breakdown: BreakdownComponent[];
  ingredients: IngredientRow[];
  statements: string[];
  warnings: string[];
  notes: string[];
  alternatives: {
    tips: { id: string; tip: string }[];
    products: { name: string; category: string; file: string; score: number; grade: string }[];
  };
  llm: LlmResult;
}

export interface Alert {
  id: string;
  level: 'high' | 'medium';
  message: string;
}

export interface EngineErrorPayload {
  type: string;
  message: string;
  hint: string | null;
}
