// Renders the webview dashboard. Pure module: returns an HTML string; every dynamic value is escaped
// and the page runs under a strict CSP (nonce-only scripts/styles, no remote resources).
import type { BreakdownComponent, IngredientRow, Report } from './types';

export interface RenderOptions {
  nonce: string;
  cspSource: string;
}

export function escapeHtml(value: unknown): string {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

const STATUS_CLASS: Record<string, string> = {
  MATCHED: 'ok',
  FUZZY: 'fuzzy',
  UNMATCHED: 'miss',
  GROUP: 'group',
  CLASS: 'group',
};

function pct(value: number | null | undefined, digits = 0): string {
  return value === null || value === undefined ? '—' : `${(value * 100).toFixed(digits)}%`;
}

function breakdownRow(c: BreakdownComponent): string {
  const width = c.max > 0 ? Math.min(100, (Math.abs(c.points) / c.max) * 100) : 0;
  const tone = c.points > 0 ? 'bonus' : c.points < 0 ? 'penalty' : 'zero';
  const sign = c.points > 0 ? '+' : '';
  const reasons = c.reasons
    .filter((r) => r.points !== 0)
    .map((r) => `<li><span class="pts">${r.points > 0 ? '+' : ''}${r.points.toFixed(1)}</span> ${r.ingredient ? `<b>${escapeHtml(r.ingredient)}</b> — ` : ''}${escapeHtml(r.detail)}</li>`)
    .join('');
  return `
    <details class="component ${c.enabled ? '' : 'disabled'}">
      <summary>
        <span class="clabel">${escapeHtml(c.label)}</span>
        <span class="bar"><span class="fill ${tone}" data-width="${width.toFixed(1)}"></span></span>
        <span class="cpoints ${tone}">${sign}${c.points.toFixed(1)}</span>
        <span class="cmax">/ ${c.max}</span>
      </summary>
      ${c.note ? `<p class="note">${escapeHtml(c.note)}</p>` : ''}
      ${reasons ? `<ul class="reasons">${reasons}</ul>` : '<p class="note">No contributions.</p>'}
    </details>`;
}

function ingredientRow(row: IngredientRow): string {
  const e = row.entry;
  const depth = Math.min(row.depth, 4);
  const match = e
    ? `${escapeHtml(e.name)} <span class="muted">${escapeHtml(e.id)}</span>`
    : row.scored
      ? row.candidates.length
        ? `<span class="muted">nearest: ${escapeHtml(row.candidates[0].name)} (${row.candidates[0].score.toFixed(2)}), not applied</span>`
        : '<span class="muted">no candidates</span>'
      : '';
  const flags = e
    ? [...(e.risk ? [`risk:${e.risk}`] : []), ...e.flags].map((f) => `<span class="flag">${escapeHtml(f)}</span>`).join(' ')
    : '';
  const method = row.method ? `${escapeHtml(row.method.replace(/_/g, ' '))}${row.confidence !== null && row.confidence < 1 ? ` · ${row.confidence.toFixed(2)}` : ''}` : '';
  return `
    <tr class="depth-${depth} ${row.scored ? '' : 'container'}">
      <td class="name" dir="auto">${escapeHtml(row.raw)}${row.percent !== null ? ` <span class="muted">${row.percent}%</span>` : ''}</td>
      <td><span class="status ${STATUS_CLASS[row.status] ?? ''}">${escapeHtml(row.status)}</span></td>
      <td>${match}<div class="muted small">${method}</div></td>
      <td class="num">${e ? e.nova : ''}</td>
      <td>${flags}</td>
      <td class="num">${row.scored ? pct(row.weight, 1) : ''}</td>
    </tr>`;
}

function list(title: string, items: string[], cls = ''): string {
  if (!items.length) {
    return '';
  }
  return `<section class="${cls}"><h2>${escapeHtml(title)}</h2><ul>${items.map((i) => `<li>${escapeHtml(i)}</li>`).join('')}</ul></section>`;
}

function llmSection(report: Report): string {
  const llm = report.llm;
  if (!llm || llm.status === 'disabled') {
    return '';
  }
  const suggestions = llm.suggestions
    .map((s) => `<li><b>${escapeHtml(s.raw)}</b> → ${s.candidate_name ? escapeHtml(s.candidate_name) : '<i>no fit</i>'} <span class="muted">${escapeHtml(s.reason)}</span></li>`)
    .join('');
  return `
    <section class="llm">
      <h2>LLM verifier <span class="pill">${escapeHtml(llm.status)}</span> <span class="pill advisory">advisory only, does not affect the score</span></h2>
      ${llm.explanation ? `<p>${escapeHtml(llm.explanation)}</p>` : ''}
      ${suggestions ? `<p class="muted">Mapping suggestions for UNMATCHED items (not applied):</p><ul>${suggestions}</ul>` : ''}
      ${llm.errors.length ? `<p class="muted">${llm.errors.map(escapeHtml).join('<br>')}</p>` : ''}
      <p class="muted small">${escapeHtml(llm.provider)} · ${escapeHtml(llm.model ?? '')}</p>
    </section>`;
}

export function renderReport(report: Report, opts: RenderOptions): string {
  const s = report.summary;
  const name = report.input.name || 'Ingredient analysis';
  const chips: [string, string][] = [
    ['Ingredients', String(s.total)],
    ['Matched', String(s.matched)],
    ['Fuzzy', String(s.fuzzy)],
    ['Unmatched', String(s.unmatched)],
    ['Additives', String(s.additives)],
    ['NOVA est.', s.nova_estimate === null ? '—' : String(s.nova_estimate)],
    ['Coverage', pct(s.coverage)],
  ];
  const products = report.alternatives.products.map(
    (p) => `<li><span class="grade-sm g-${escapeHtml(p.grade)}">${escapeHtml(p.grade)}</span> ${escapeHtml(p.name)} <span class="muted">${p.score}/100</span></li>`,
  );
  const direction = report.input.direction === 'rtl' ? 'rtl' : 'ltr';
  const alerts = (report.alerts ?? []).length
    ? `<div class="alerts" role="status">${(report.alerts ?? [])
        .map((a) => `<span class="alert ${a.level === 'high' ? 'high' : 'medium'}" data-id="${escapeHtml(a.id)}">${escapeHtml(a.level.toUpperCase())} · ${escapeHtml(a.message)}</span>`)
        .join('')}</div>`
    : '';
  const tips = report.alternatives.tips.map((t) => `<li>${escapeHtml(t.tip)}</li>`);
  const csp = [
    "default-src 'none'",
    `style-src 'nonce-${opts.nonce}'`,
    `script-src 'nonce-${opts.nonce}'`,
    `img-src ${opts.cspSource} data:`,
  ].join('; ');

  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta http-equiv="Content-Security-Policy" content="${csp}">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>IngredientGuard report</title>
<style nonce="${opts.nonce}">
  body { font-family: var(--vscode-font-family); color: var(--vscode-foreground); background: var(--vscode-editor-background); padding: 0 20px 40px; line-height: 1.45; }
  h1 { font-size: 1.4em; margin: 0; } h2 { font-size: 1.05em; margin: 1.6em 0 .5em; }
  .muted { color: var(--vscode-descriptionForeground); } .small { font-size: .85em; }
  header { display: flex; gap: 20px; align-items: center; padding: 18px 0; border-bottom: 1px solid var(--vscode-panel-border); }
  .grade { width: 84px; height: 84px; border-radius: 16px; display: flex; flex-direction: column; align-items: center; justify-content: center; color: #fff; font-weight: 700; }
  .grade .letter { font-size: 2.4em; line-height: 1; } .grade .score { font-size: .9em; opacity: .95; }
  .g-A { background: #1e8e3e; } .g-B { background: #7cb342; } .g-C { background: #f9a825; color: #222; } .g-D { background: #ef6c00; } .g-E { background: #c62828; }
  .grade-sm { display: inline-block; width: 1.5em; text-align: center; border-radius: 4px; color: #fff; font-weight: 700; }
  .actions { margin-left: auto; display: flex; gap: 8px; }
  button { background: var(--vscode-button-background); color: var(--vscode-button-foreground); border: none; padding: 6px 12px; border-radius: 3px; cursor: pointer; }
  button:hover { background: var(--vscode-button-hoverBackground); }
  .chips { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 14px; }
  .chip { border: 1px solid var(--vscode-panel-border); border-radius: 12px; padding: 2px 10px; font-size: .9em; }
  .chip b { margin-left: 4px; }
  .component { border-bottom: 1px solid var(--vscode-panel-border); padding: 4px 0; }
  .component summary { display: grid; grid-template-columns: 210px 1fr 60px 50px; gap: 10px; align-items: center; cursor: pointer; }
  .component.disabled { opacity: .55; }
  .bar { height: 8px; background: var(--vscode-editorWidget-background); border-radius: 4px; overflow: hidden; }
  .fill { display: block; height: 100%; width: 0; } .fill.penalty { background: #e53935; } .fill.bonus { background: #43a047; }
  .cpoints { text-align: right; font-variant-numeric: tabular-nums; } .cpoints.penalty { color: #ef5350; } .cpoints.bonus { color: #66bb6a; }
  .reasons { margin: 6px 0 8px 18px; padding: 0; } .reasons .pts { display: inline-block; min-width: 3em; font-variant-numeric: tabular-nums; }
  .note { margin: 6px 0; color: var(--vscode-descriptionForeground); font-size: .9em; }
  table { border-collapse: collapse; width: 100%; font-size: .92em; }
  th, td { text-align: left; padding: 5px 8px; border-bottom: 1px solid var(--vscode-panel-border); vertical-align: top; }
  th { color: var(--vscode-descriptionForeground); font-weight: 600; } td.num { text-align: right; font-variant-numeric: tabular-nums; }
  tr.container td { color: var(--vscode-descriptionForeground); font-style: italic; }
  .depth-1 td.name { padding-inline-start: 24px; } .depth-2 td.name { padding-inline-start: 40px; } .depth-3 td.name { padding-inline-start: 56px; } .depth-4 td.name { padding-inline-start: 72px; }
  .status { font-size: .78em; font-weight: 700; padding: 1px 6px; border-radius: 3px; }
  .status.ok { background: rgba(67,160,71,.2); color: #66bb6a; } .status.fuzzy { background: rgba(249,168,37,.2); color: #fbc02d; }
  .status.miss { background: rgba(229,57,53,.2); color: #ef5350; } .status.group { background: rgba(128,128,128,.2); }
  .flag { display: inline-block; font-size: .75em; border: 1px solid var(--vscode-panel-border); border-radius: 3px; padding: 0 4px; margin: 1px 0; }
  .pill { font-size: .75em; border-radius: 8px; padding: 1px 8px; background: var(--vscode-badge-background); color: var(--vscode-badge-foreground); font-weight: normal; }
  .pill.advisory { background: transparent; border: 1px solid var(--vscode-panel-border); color: var(--vscode-descriptionForeground); }
  section.llm { border-left: 3px solid var(--vscode-textLink-foreground); padding-left: 12px; }
  table[data-direction="rtl"] td.name { text-align: right; unicode-bidi: plaintext; }
  .alerts { display: flex; flex-direction: column; gap: 6px; margin-top: 14px; }
  .alert { border-radius: 4px; padding: 6px 10px; font-weight: 600; border-left: 4px solid; }
  .alert.high { background: rgba(229,57,53,.15); border-color: #e53935; }
  .alert.medium { background: rgba(249,168,37,.15); border-color: #f9a825; }
  footer { margin-top: 2em; font-size: .8em; color: var(--vscode-descriptionForeground); word-break: break-all; }
</style>
</head>
<body>
  <header>
    <div class="grade g-${escapeHtml(report.grade)}" aria-label="Grade ${escapeHtml(report.grade)}, score ${report.score} of 100">
      <span class="letter">${escapeHtml(report.grade)}</span><span class="score">${report.score}/100</span>
    </div>
    <div>
      <h1 dir="auto">${escapeHtml(name)}</h1>
      <div class="muted">${escapeHtml(report.input.category ?? '')}${report.input.category ? ' · ' : ''}source: ${escapeHtml(report.input.source)} · profile: ${escapeHtml(String(report.settings.profile.strictness ?? 'balanced'))} · label language: ${escapeHtml((report.settings.locales ?? ['en']).join('+'))}${direction === 'rtl' ? ' (RTL)' : ''}</div>
    </div>
    <div class="actions">
      <button id="export" type="button">Export JSON</button>
    </div>
  </header>
  ${alerts}
  <div class="chips">${chips.map(([k, v]) => `<span class="chip">${escapeHtml(k)}<b>${escapeHtml(v)}</b></span>`).join('')}</div>

  <section>
    <h2>Score breakdown <span class="muted small">100 + components, clamped to 0–100 · click a row for reasons</span></h2>
    ${report.breakdown.map(breakdownRow).join('')}
  </section>

  ${list('Notes', report.notes)}

  <section>
    <h2>Ingredients</h2>
    <table data-direction="${direction}">
      <thead><tr><th>Label text</th><th>Status</th><th>Dataset match</th><th>NOVA</th><th>Flags</th><th>Est. share</th></tr></thead>
      <tbody>${report.ingredients.map(ingredientRow).join('')}</tbody>
    </table>
  </section>

  ${list('Label statements (not scored)', report.statements)}
  ${list('Parser warnings', report.warnings)}
  ${tips.length ? `<section><h2>Cleaner choices</h2><ul>${tips.join('')}</ul></section>` : ''}
  ${products.length ? `<section><h2>Higher-scoring products in the catalog</h2><ul>${products.join('')}</ul></section>` : ''}
  ${llmSection(report)}

  <footer>
    ${escapeHtml(report.engine.name)} ${escapeHtml(report.engine.version)} · dataset ${escapeHtml(report.engine.dataset_version)}<br>
    fingerprint ${escapeHtml(report.engine.fingerprint)}<br>
    Informational only; not medical or dietary advice.
  </footer>
<script nonce="${opts.nonce}">
  const vscode = acquireVsCodeApi();
  document.querySelectorAll('.fill[data-width]').forEach((el) => { el.style.width = el.dataset.width + '%'; });
  document.getElementById('export').addEventListener('click', () => vscode.postMessage({ type: 'export' }));
</script>
</body>
</html>`;
}
