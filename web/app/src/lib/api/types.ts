// TypeScript shape of the engine's analysis report.
//
// These types describe the JSON payload returned by `POST /api/analyze`
// (which proxies `ingredientguard.analyze.analyze_text`). The *shape*
// mirrors `pipeline/ingredientguard/analyze.py`, but no scoring logic
// lives here — the frontend is a display surface. If the engine adds
// optional fields, this file stays valid thanks to the unknown/optional
// annotations.

export type Direction = 'ltr' | 'rtl';

export interface AnalyzeRequestBody {
  text: string;
  threshold?: number;
  profile?: Record<string, unknown>;
  locale?: 'auto' | 'en' | 'he' | 'en,he' | 'he,en';
}

export interface EngineInfo {
  name: string;
  version: string;
  dataset_version: string;
  fingerprint: string;
}

export interface InputInfo {
  source: string;
  text: string;
  direction: Direction;
  name?: string | null;
  category?: string | null;
  barcode?: string | null;
}

export interface SettingsInfo {
  threshold: number;
  profile: Record<string, unknown>;
  locales: string[];
}

export interface AlertRow {
  id: string;
  level: string; // 'info' | 'medium' | 'high' etc. — not an enum, just displayed.
  message: string;
}

export interface Summary {
  total: number;
  matched: number;
  fuzzy: number;
  unmatched: number;
  coverage: number;
  additives?: number;
  additive_codes?: string[];
  processed?: number;
  ultra_processed?: number;
  nova_estimate?: number | null;
  added_sugar_sources?: number;
  flags?: string[];
}

export interface BreakdownReason {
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
  reasons: BreakdownReason[];
}

export interface DatasetEntry {
  id: string;
  name: string;
  category: string;
  nova: number;
  flags: string[];
  source: string;
  risk?: 'low' | 'unrated' | 'moderate' | 'high';
  function?: string;
}

export interface IngredientRow {
  path: string;
  parent: string | null;
  depth: number;
  role: 'leaf' | 'group' | 'class';
  raw: string;
  normalized: string;
  start: number;
  end: number;
  percent: number | null;
  e_number: string | null;
  detail: string | null;
  conjunction: boolean;
  scored: boolean;
  weight: number | null;
  status: 'MATCHED' | 'FUZZY' | 'UNMATCHED' | 'GROUP' | 'CLASS';
  method: string | null;
  confidence: number | null;
  matched_alias: string | null;
  entry: DatasetEntry | null;
  candidates: Array<{ id: string; name: string; score: number }>;
}

export interface AlternativeTip {
  key?: string;
  tip: string;
  reason?: string | null;
}

export interface AlternativeProduct {
  name: string;
  score: number;
  grade: string;
  category?: string | null;
  source?: string | null;
}

export interface MohLabel {
  /** One of the three Israel MoH 2026 thresholds: sugar / salt /
   *  saturated_fat. */
  nutrient: 'sugar' | 'salt' | 'saturated_fat' | string;
  threshold_g_100: number;
  value_g_100: number;
}

export interface Report {
  schema_version: number;
  engine: EngineInfo;
  input: InputInfo;
  settings: SettingsInfo;
  score: number;
  grade: string;
  alerts: AlertRow[];
  summary: Summary;
  breakdown: BreakdownComponent[];
  ingredients: IngredientRow[];
  statements: string[];
  warnings: string[];
  notes: string[];
  alternatives?: { tips: AlternativeTip[]; products: AlternativeProduct[] };
  /** MoH 2026 red-sticker labels — populated by the API when the
   *  product carries per-100g/100mL nutriments that cross the sugar /
   *  salt / saturated-fat thresholds. Absent (undefined) when no
   *  nutriments were available. */
  moh_labels?: MohLabel[];
  llm?: { status: string; explanation?: string | null; errors?: string[] };
}
