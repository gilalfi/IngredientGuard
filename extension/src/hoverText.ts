// Hover markdown for one ingredient row. Pure module; all dynamic text is escaped.
import type { IngredientRow } from './types';

export function escapeMarkdown(text: string): string {
  return text.replace(/[\\`*_{}[\]()#+\-.!|<>~]/g, (c) => `\\${c}`);
}

export function hoverMarkdown(row: IngredientRow): string {
  const lines: string[] = [];
  const raw = escapeMarkdown(row.raw.length > 80 ? `${row.raw.slice(0, 79)}…` : row.raw);
  if (!row.scored) {
    const kind = row.role === 'class' ? 'functional class label' : row.conjunction ? 'paired ingredients ("A and B")' : 'compound ingredient';
    lines.push(`**IngredientGuard** · \`${row.status}\``, '', `${raw} — ${kind}; its sub-ingredients are scored individually.`);
    return lines.join('\n');
  }
  const confidence = row.confidence !== null ? ` · ${(row.confidence * 100).toFixed(0)}%` : '';
  const method = row.method ? ` (${escapeMarkdown(row.method.replace(/_/g, ' '))}${confidence})` : '';
  lines.push(`**IngredientGuard** · \`${row.status}\`${method}`, '');
  const entry = row.entry;
  if (!entry) {
    lines.push(`${raw} is not in the dataset. It was **not** guessed; a small uncertainty penalty applies.`);
    if (row.candidates.length) {
      const names = row.candidates.slice(0, 3).map((c) => `${escapeMarkdown(c.name)} (${c.score.toFixed(2)})`);
      lines.push('', `Nearest candidates (not applied): ${names.join(', ')}`);
    }
    return lines.join('\n');
  }
  const ident = entry.type === 'additive' ? `${escapeMarkdown(entry.id)} · ${escapeMarkdown(entry.function ?? '')}` : escapeMarkdown(entry.id);
  lines.push(`${raw} → **${escapeMarkdown(entry.name)}** (${ident})`, '');
  const facts = [`NOVA ${entry.nova}`, `category: ${escapeMarkdown(entry.category)}`];
  if (entry.risk) {
    facts.push(`concern tier: ${entry.risk}`);
  }
  lines.push(facts.join(' · '));
  if (entry.flags.length) {
    lines.push('', `flags: ${entry.flags.map((f) => `\`${f.replace(/`/g, '')}\``).join(' ')}`);
  }
  if (row.weight !== null) {
    lines.push('', `Estimated share of product: ~${(row.weight * 100).toFixed(1)}%${row.percent !== null ? ` (declared ${row.percent}%)` : ''}`);
  }
  return lines.join('\n');
}
