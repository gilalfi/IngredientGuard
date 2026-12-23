// Turns a report into editor-agnostic diagnostic specs. Pure module.
import type { IngredientRow, Report } from './types';

export type Severity = 'error' | 'warning' | 'information' | 'hint';

export interface DiagnosticSpec {
  /** Code-point offsets into report.input.text. */
  start: number;
  end: number;
  severity: Severity;
  message: string;
  code: string;
}

export interface DiagnosticOptions {
  flagAddedSugars: boolean;
  dairyFreeFocus: boolean;
}

function closest(row: IngredientRow): string {
  const c = row.candidates[0];
  return c ? ` Closest dataset entry: "${c.name}" (similarity ${c.score.toFixed(2)}), not applied.` : '';
}

export function buildDiagnosticSpecs(report: Report, options: DiagnosticOptions): DiagnosticSpec[] {
  const specs: DiagnosticSpec[] = [];
  const at = (row: IngredientRow, severity: Severity, code: string, message: string) =>
    specs.push({ start: row.start, end: row.end, severity, code, message });

  for (const row of report.ingredients) {
    if (!row.scored) {
      continue;
    }
    if (row.status === 'UNMATCHED') {
      at(row, 'information', 'unmatched', `"${row.raw}" is not in the dataset (UNMATCHED).${closest(row)}`);
      continue;
    }
    const entry = row.entry;
    if (!entry) {
      continue;
    }
    if (row.status === 'FUZZY') {
      at(row, 'hint', 'fuzzy', `Matched by similarity to "${entry.name}" (confidence ${(row.confidence ?? 0).toFixed(2)}). Verify.`);
    }
    if (entry.flags.includes('trans_fat')) {
      at(row, 'warning', 'trans-fat', `${entry.name}: hydrogenated fat (trans fat source).`);
    }
    if (entry.type === 'additive' && entry.risk === 'high') {
      at(row, 'warning', 'additive-high', `${entry.id} ${entry.name} (${entry.function}): high-concern additive tier.`);
    } else if (entry.type === 'additive' && entry.risk === 'moderate') {
      at(row, 'information', 'additive-moderate', `${entry.id} ${entry.name} (${entry.function}): moderate-concern additive tier.`);
    }
    if (options.flagAddedSugars && entry.flags.includes('added_sugar')) {
      at(row, 'information', 'added-sugar', `${entry.name}: added sugar.`);
    }
    if (options.dairyFreeFocus && entry.flags.includes('dairy')) {
      at(row, 'warning', 'dairy', `${entry.name}: contains dairy (dairy-free focus).`);
    }
  }
  if (report.warnings.length) {
    const first = report.ingredients[0];
    const start = first ? first.start : 0;
    for (const w of report.warnings) {
      specs.push({ start, end: start + 1, severity: 'information', code: 'parse-warning', message: `Parser: ${w}` });
    }
  }
  return specs;
}

/** Deepest row whose [start, end) contains the code-point offset `cp`. */
export function rowAt(report: Report, cp: number): IngredientRow | undefined {
  let best: IngredientRow | undefined;
  for (const row of report.ingredients) {
    if (cp >= row.start && cp < row.end && (!best || row.depth >= best.depth)) {
      best = row;
    }
  }
  return best;
}
