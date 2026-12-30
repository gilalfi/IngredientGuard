<script lang="ts">
  import { t } from '$lib/i18n';
  import type { Report } from '$lib/api/types';
  import GradeBadge from './GradeBadge.svelte';

  export let report: Report;

  $: scoredRows = report.ingredients.filter((row) => row.scored);
  $: coveragePct = Math.round(report.summary.coverage * 100);
</script>

<article class="report" dir={report.input.direction} data-testid="report">
  <header class="report-header">
    <h2>{$t('report.heading')}</h2>
    <GradeBadge grade={report.grade} score={report.score} />
  </header>

  <dl class="meta" data-testid="report-meta">
    <div>
      <dt>{$t('report.coverage')}</dt>
      <dd>{coveragePct}%</dd>
    </div>
    <div>
      <dt>{$t('report.fingerprint')}</dt>
      <dd class="mono" title={report.engine.fingerprint}>
        {report.engine.fingerprint.slice(0, 12)}…
      </dd>
    </div>
  </dl>

  {#if report.alerts.length > 0}
    <section class="alerts" data-testid="report-alerts">
      <h3>{$t('report.alerts')}</h3>
      <ul>
        {#each report.alerts as alert (alert.id)}
          <li class="alert alert-{alert.level}" data-alert-id={alert.id}>
            <strong>{alert.level.toUpperCase()}</strong>
            <span>{alert.message}</span>
          </li>
        {/each}
      </ul>
    </section>
  {/if}

  <section class="breakdown" data-testid="report-breakdown">
    <h3>{$t('report.breakdown')}</h3>
    <table>
      <thead>
        <tr>
          <th>{$t('report.breakdown.component')}</th>
          <th class="num">{$t('report.breakdown.points')}</th>
          <th class="num">{$t('report.breakdown.cap')}</th>
        </tr>
      </thead>
      <tbody>
        {#each report.breakdown as component (component.key)}
          <tr data-component-key={component.key} class:disabled={!component.enabled}>
            <td>
              {component.label}
              {#if !component.enabled}
                <small>({$t('report.breakdown.disabled')})</small>
              {/if}
            </td>
            <td class="num">{component.points.toFixed(1)}</td>
            <td class="num">{component.max.toFixed(1)}</td>
          </tr>
        {/each}
      </tbody>
    </table>
  </section>

  <section class="lineage" data-testid="report-lineage">
    <h3>{$t('report.ingredients')}</h3>
    <table>
      <thead>
        <tr>
          <th>{$t('report.ingredients.status')}</th>
          <th>{$t('report.ingredients.name')}</th>
          <th>{$t('report.ingredients.nova')}</th>
          <th>{$t('report.ingredients.source')}</th>
          <th>{$t('report.ingredients.flags')}</th>
        </tr>
      </thead>
      <tbody>
        {#each scoredRows as row (row.path)}
          <tr data-ingredient-path={row.path} data-status={row.status}>
            <td class="status status-{row.status.toLowerCase()}">{row.status}</td>
            <td class="name">
              {#if row.entry}
                {row.entry.name}
              {:else}
                <em>{row.raw || $t('report.ingredients.unmatched')}</em>
                {#if row.candidates && row.candidates.length > 0}
                  <small> · {$t('report.ingredients.nearest')}: {row.candidates[0].name}</small>
                {/if}
              {/if}
            </td>
            <td class="num">{row.entry?.nova ?? '—'}</td>
            <td>{row.entry?.source ?? '—'}</td>
            <td class="flags">
              {#if row.entry?.flags?.length}
                {row.entry.flags.join(', ')}
              {:else}
                —
              {/if}
            </td>
          </tr>
        {/each}
      </tbody>
    </table>
  </section>

  {#if report.moh_labels && report.moh_labels.length > 0}
    <section class="moh" data-testid="report-moh-labels">
      <h3>{$t('report.moh_labels')}</h3>
      <ul>
        {#each report.moh_labels as label}
          <li class="moh-row" data-nutrient={label.nutrient}>
            <strong>{$t('moh.nutrient.' + label.nutrient)}</strong>
            <span>
              {label.value_g_100.toFixed(2)} g / 100 g
              <small>({$t('moh.threshold')} {label.threshold_g_100} g)</small>
            </span>
          </li>
        {/each}
      </ul>
    </section>
  {/if}

  {#if report.alternatives && (report.alternatives.tips.length > 0 || report.alternatives.products.length > 0)}
    <section class="alternatives" data-testid="report-alternatives">
      <h3>{$t('report.alternatives')}</h3>
      {#if report.alternatives.tips.length > 0}
        <ul class="tips" data-testid="report-alternatives-tips">
          {#each report.alternatives.tips as tip}
            <li>
              {tip.tip}
              {#if tip.reason}
                <small> — {tip.reason}</small>
              {/if}
            </li>
          {/each}
        </ul>
      {/if}
      {#if report.alternatives.products.length > 0}
        <ol class="alt-products" data-testid="report-alternatives-products">
          {#each report.alternatives.products as product}
            <li>
              <span class="alt-grade" data-grade={product.grade}>{product.grade}</span>
              <span class="alt-score">{product.score}</span>
              <span class="alt-name">{product.name}</span>
              {#if product.category}
                <small class="alt-cat"> · {product.category}</small>
              {/if}
            </li>
          {/each}
        </ol>
      {/if}
    </section>
  {/if}

  {#if report.statements && report.statements.length > 0}
    <section class="statements" data-testid="report-statements">
      <h3>{$t('report.statements')}</h3>
      <ul>
        {#each report.statements as line}
          <li>{line}</li>
        {/each}
      </ul>
    </section>
  {/if}

  {#if report.notes && report.notes.length > 0}
    <section class="notes" data-testid="report-notes">
      <h3>{$t('report.notes')}</h3>
      <ul>
        {#each report.notes as line}
          <li>{line}</li>
        {/each}
      </ul>
    </section>
  {/if}
</article>

<style>
  .report {
    display: grid;
    gap: 20px;
    padding: 20px 0;
  }
  .report-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
  }
  .report-header h2 { margin: 0; font-size: 18px; }
  .meta {
    display: flex;
    gap: 20px;
    margin: 0;
    padding: 0;
    font-size: 13px;
    color: #475569;
  }
  .meta dt { font-weight: 600; margin-bottom: 2px; }
  .meta dd { margin: 0; }
  .mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
  section h3 { margin: 0 0 8px 0; font-size: 14px; font-weight: 600; }
  ul { margin: 0; padding-inline-start: 20px; display: grid; gap: 4px; }
  .alert { padding: 8px 10px; border-radius: 6px; border: 1px solid #e2e8f0; background: #f8fafc; }
  .alert strong { font-size: 11px; letter-spacing: 0.05em; margin-inline-end: 8px; }
  .alert-high { background: #fee2e2; border-color: #fca5a5; }
  .alert-medium { background: #fef3c7; border-color: #fcd34d; }
  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th, td { padding: 6px 8px; border-bottom: 1px solid #eee; text-align: start; }
  th { color: #475569; font-weight: 600; background: #f8fafc; }
  td.num, th.num { text-align: end; font-variant-numeric: tabular-nums; }
  tr.disabled td { color: #94a3b8; }
  .status { font-weight: 600; font-size: 12px; }
  .status-matched { color: #065f46; }
  .status-fuzzy { color: #78350f; }
  .status-unmatched { color: #991b1b; }
  .flags { color: #475569; font-size: 12px; }

  /* MoH red-sticker labels */
  .moh ul { list-style: none; padding: 0; margin: 0; display: grid; gap: 4px; }
  .moh-row {
    display: flex; justify-content: space-between; gap: 12px;
    background: #fee2e2; border: 1px solid #fca5a5;
    padding: 6px 10px; border-radius: 6px; color: #7f1d1d; font-size: 13px;
  }
  .moh-row strong { letter-spacing: 0.02em; text-transform: uppercase; font-size: 11px; }
  .moh-row small { color: #9f1239; }

  /* Alternatives */
  .alternatives .tips { margin: 0 0 10px 0; padding-inline-start: 20px; display: grid; gap: 4px; }
  .alternatives .tips li { font-size: 13px; color: #0f172a; }
  .alternatives .tips small { color: #64748b; }
  .alternatives .alt-products { list-style: none; padding: 0; margin: 0; display: grid; gap: 6px; }
  .alternatives .alt-products li {
    display: grid;
    grid-template-columns: 26px 40px 1fr auto;
    align-items: center;
    gap: 8px;
    padding: 4px 8px;
    border: 1px solid #e2e8f0;
    border-radius: 6px;
    background: #fff;
  }
  .alt-grade { font-weight: 700; text-align: center; }
  .alt-grade[data-grade='A'] { color: #065f46; }
  .alt-grade[data-grade='B'] { color: #3f6212; }
  .alt-grade[data-grade='C'] { color: #854d0e; }
  .alt-grade[data-grade='D'] { color: #9a3412; }
  .alt-grade[data-grade='E'] { color: #991b1b; }
  .alt-score { font-variant-numeric: tabular-nums; color: #334155; font-size: 13px; }
  .alt-name { color: #0f172a; font-size: 13px; }
  .alt-cat { color: #64748b; font-size: 11px; }
</style>
