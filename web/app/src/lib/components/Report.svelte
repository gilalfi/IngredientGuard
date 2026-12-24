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
</style>
