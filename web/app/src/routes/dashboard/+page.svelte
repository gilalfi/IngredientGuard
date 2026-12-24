<script lang="ts">
  import { onDestroy, onMount } from 'svelte';
  import { t } from '$lib/i18n';
  import {
    fetchDashboard,
    type CoverageRow,
    type DatasetQualityRow,
    type LineageFlowRow,
    type Manifest,
    type OperationalRow,
    type ScoreComponentRow,
    type UnmatchedRow,
  } from '$lib/api/bi';
  import LineChart from '$lib/charts/LineChart.svelte';
  import BarChart from '$lib/charts/BarChart.svelte';

  let loaded = false;
  let manifest: Manifest | null = null;
  let manifestError: string | undefined;
  let operational: OperationalRow[] | null = null;
  let coverage: CoverageRow[] | null = null;
  let unmatched: UnmatchedRow[] | null = null;
  let lineage: LineageFlowRow[] | null = null;
  let components: ScoreComponentRow[] | null = null;
  let quality: DatasetQualityRow[] | null = null;

  let controller: AbortController | undefined;

  onMount(async () => {
    controller = new AbortController();
    const data = await fetchDashboard(controller.signal);
    manifest = data.manifest;
    manifestError = data.manifestError;
    operational = data.views.v_bi_operational as OperationalRow[] | null;
    coverage = data.views.v_bi_coverage as CoverageRow[] | null;
    unmatched = data.views.v_bi_unmatched_hotlist as UnmatchedRow[] | null;
    lineage = data.views.v_bi_lineage_flow as LineageFlowRow[] | null;
    components = data.views.v_bi_score_components as ScoreComponentRow[] | null;
    quality = data.views.v_bi_dataset_quality as DatasetQualityRow[] | null;
    loaded = true;
  });

  onDestroy(() => {
    controller?.abort();
  });

  $: analysesPoints =
    operational?.map((row) => ({ x: row.day, y: row.analyses })) ?? [];
  $: cacheHitRatePoints =
    operational?.map((row) => ({ x: row.day, y: row.cache_hit_rate })) ?? [];
  $: coveragePoints = coverage?.map((row) => ({ x: row.day, y: row.avg_coverage })) ?? [];

  $: unmatchedBars =
    unmatched?.slice(0, 20).map((row) => ({
      // Snapshot pipeline dropped `raw_text`/`sample_raw_text`, so the hash
      // is the only identifier. We render only the prefix so the hash isn't
      // shouting at the user.
      label: `${row.raw_text_hash.slice(0, 12)}…`,
      value: row.occurrences,
    })) ?? [];

  $: componentBars =
    components?.map((row) => ({
      label: row.component_key,
      value: row.avg_points,
    })) ?? [];
</script>

<section class="dashboard" data-testid="dashboard">
  <header class="dashboard-header">
    <h2>{$t('dashboard.title')}</h2>
    <p>{$t('dashboard.subtitle')}</p>
  </header>

  {#if loaded}
    {#if manifest}
      <aside class="manifest" data-testid="dashboard-manifest">
        <dl>
          <div>
            <dt>{$t('dashboard.manifest.generated_at')}</dt>
            <dd>{manifest.generated_at}</dd>
          </div>
          <div>
            <dt>{$t('dashboard.manifest.dataset_version')}</dt>
            <dd>{manifest.dataset_version ?? '—'}</dd>
          </div>
          <div>
            <dt>{$t('dashboard.manifest.k_anonymity_floor')}</dt>
            <dd data-testid="k-anonymity-floor">≥ {manifest.k_anonymity_floor}</dd>
          </div>
          <div>
            <dt>{$t('dashboard.manifest.redacted_columns')}</dt>
            <dd class="mono">{manifest.redacted_columns.join(', ')}</dd>
          </div>
        </dl>
      </aside>
    {:else}
      <aside class="manifest manifest-missing" data-testid="dashboard-manifest-missing">
        <p>{$t('dashboard.manifest_unavailable')}{manifestError ? ` (${manifestError})` : ''}</p>
      </aside>
    {/if}

    <div class="grid">
      <div>
        {#if operational === null}
          <p class="panel-unavailable" data-testid="panel-unavailable-operational">
            {$t('dashboard.panel_unavailable')}: v_bi_operational
          </p>
        {:else}
          <LineChart
            title={$t('chart.daily_analyses')}
            points={analysesPoints}
            yLabel={$t('chart.daily_analyses.hint')}
          />
        {/if}
      </div>

      <div>
        {#if operational === null}
          <p class="panel-unavailable" data-testid="panel-unavailable-cache">
            {$t('dashboard.panel_unavailable')}: v_bi_operational
          </p>
        {:else}
          <LineChart
            title={$t('chart.cache_hit_rate')}
            points={cacheHitRatePoints}
            yLabel={$t('chart.cache_hit_rate.hint')}
          />
        {/if}
      </div>

      <div>
        {#if coverage === null}
          <p class="panel-unavailable" data-testid="panel-unavailable-coverage">
            {$t('dashboard.panel_unavailable')}: v_bi_coverage
          </p>
        {:else}
          <LineChart
            title={$t('chart.coverage')}
            points={coveragePoints}
            yLabel={$t('chart.coverage.hint')}
          />
        {/if}
      </div>

      <div>
        {#if unmatched === null}
          <p class="panel-unavailable" data-testid="panel-unavailable-unmatched">
            {$t('dashboard.panel_unavailable')}: v_bi_unmatched_hotlist
          </p>
        {:else}
          <BarChart
            title={$t('chart.unmatched_top')}
            rows={unmatchedBars}
            valueFormatter={(v) => `${Math.round(v)}`}
          />
        {/if}
      </div>

      <div>
        {#if components === null}
          <p class="panel-unavailable" data-testid="panel-unavailable-components">
            {$t('dashboard.panel_unavailable')}: v_bi_score_components
          </p>
        {:else}
          <BarChart title={$t('chart.score_components')} rows={componentBars} />
        {/if}
      </div>

      <div>
        {#if lineage === null}
          <p class="panel-unavailable" data-testid="panel-unavailable-lineage">
            {$t('dashboard.panel_unavailable')}: v_bi_lineage_flow
          </p>
        {:else}
          <figure class="table-figure" data-testid="table-lineage">
            <figcaption>{$t('table.lineage_flow')}</figcaption>
            {#if lineage.length === 0}
              <p class="empty">{$t('dashboard.no_rows')}</p>
            {:else}
              <table>
                <thead>
                  <tr>
                    <th>{$t('table.lineage_flow.source')}</th>
                    <th>{$t('table.lineage_flow.method')}</th>
                    <th>{$t('table.lineage_flow.status')}</th>
                    <th class="num">n</th>
                  </tr>
                </thead>
                <tbody>
                  {#each lineage as row, i}
                    <tr data-row-index={i}>
                      <td>{row.source}</td>
                      <td>{row.method}</td>
                      <td>{row.status}</td>
                      <td class="num">{row.n}</td>
                    </tr>
                  {/each}
                </tbody>
              </table>
            {/if}
          </figure>
        {/if}
      </div>

      <div>
        {#if quality === null}
          <p class="panel-unavailable" data-testid="panel-unavailable-quality">
            {$t('dashboard.panel_unavailable')}: v_bi_dataset_quality
          </p>
        {:else}
          <figure class="table-figure" data-testid="table-quality">
            <figcaption>{$t('table.dataset_quality')}</figcaption>
            {#if quality.length === 0}
              <p class="empty">{$t('dashboard.no_rows')}</p>
            {:else}
              <table>
                <thead>
                  <tr>
                    <th>{$t('table.dataset_quality.version')}</th>
                    <th>{$t('table.dataset_quality.built')}</th>
                    <th class="num">{$t('table.dataset_quality.ingredients')}</th>
                    <th class="num">{$t('table.dataset_quality.additives')}</th>
                    <th class="num">{$t('table.dataset_quality.heuristic_ratio')}</th>
                    <th class="num">{$t('table.dataset_quality.times_used')}</th>
                  </tr>
                </thead>
                <tbody>
                  {#each quality as row (row.dataset_fingerprint)}
                    <tr>
                      <td>{row.dataset_version}</td>
                      <td>{row.built_at}</td>
                      <td class="num">{row.ingredient_count}</td>
                      <td class="num">{row.additive_count}</td>
                      <td class="num">
                        {row.heuristic_nova_ratio === null
                          ? '—'
                          : `${Math.round(row.heuristic_nova_ratio * 100)}%`}
                      </td>
                      <td class="num">{row.times_used}</td>
                    </tr>
                  {/each}
                </tbody>
              </table>
            {/if}
          </figure>
        {/if}
      </div>
    </div>
  {:else}
    <p class="loading" data-testid="dashboard-loading">{$t('dashboard.loading')}</p>
  {/if}
</section>

<style>
  .dashboard {
    display: grid;
    gap: 20px;
    padding: 20px 0;
  }
  .dashboard-header h2 {
    margin: 0 0 4px 0;
    font-size: 20px;
  }
  .dashboard-header p {
    margin: 0;
    color: #475569;
    font-size: 13px;
  }
  .manifest {
    background: #fff;
    border: 1px solid #e5e7eb;
    border-radius: 8px;
    padding: 10px 12px;
  }
  .manifest dl {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
    gap: 12px;
    margin: 0;
  }
  .manifest dt {
    font-size: 11px;
    color: #64748b;
    text-transform: uppercase;
    letter-spacing: 0.04em;
  }
  .manifest dd {
    margin: 2px 0 0;
    font-size: 13px;
    color: #0f172a;
  }
  .manifest .mono {
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 11px;
    color: #475569;
    word-break: break-word;
  }
  .manifest-missing {
    color: #991b1b;
    background: #fee2e2;
    border-color: #fca5a5;
  }
  .grid {
    display: grid;
    gap: 16px;
    grid-template-columns: repeat(auto-fit, minmax(360px, 1fr));
  }
  .table-figure {
    margin: 0;
    background: #fff;
    border: 1px solid #e5e7eb;
    border-radius: 8px;
    padding: 10px 12px;
  }
  .table-figure figcaption {
    font-weight: 600;
    font-size: 13px;
    margin-bottom: 6px;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    font-size: 12px;
  }
  th,
  td {
    text-align: start;
    padding: 4px 8px;
    border-bottom: 1px solid #f1f5f9;
  }
  th {
    color: #475569;
    font-weight: 600;
    background: #f8fafc;
  }
  td.num,
  th.num {
    text-align: end;
    font-variant-numeric: tabular-nums;
  }
  .panel-unavailable {
    background: #fef3c7;
    border: 1px solid #fcd34d;
    color: #78350f;
    padding: 12px;
    border-radius: 8px;
    font-size: 13px;
  }
  .empty,
  .loading {
    color: #94a3b8;
    font-style: italic;
    text-align: center;
    margin: 12px 0;
  }
</style>
