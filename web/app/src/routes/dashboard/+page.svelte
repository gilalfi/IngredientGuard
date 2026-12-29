<script lang="ts">
  import { onDestroy, onMount } from 'svelte';
  import { t } from '$lib/i18n';
  import {
    fetchDashboard,
    fetchMarketBI,
    type CoverageRow,
    type DatasetQualityRow,
    type LineageFlowRow,
    type Manifest,
    type MarketCategorySummary,
    type MarketManifest,
    type MarketTopOffenders,
    type OperationalRow,
    type ScoreComponentRow,
    type UnmatchedRow,
  } from '$lib/api/bi';
  import MarketTab from '$lib/components/MarketTab.svelte';
  import ObservabilityTab from '$lib/components/ObservabilityTab.svelte';

  type Tab = 'market' | 'observability';
  let activeTab: Tab = 'market';
  let loaded = false;

  // Data Observability state.
  let manifest: Manifest | null = null;
  let manifestError: string | undefined;
  let operational: OperationalRow[] | null = null;
  let coverage: CoverageRow[] | null = null;
  let unmatched: UnmatchedRow[] | null = null;
  let lineage: LineageFlowRow[] | null = null;
  let components: ScoreComponentRow[] | null = null;
  let quality: DatasetQualityRow[] | null = null;

  // Market BI state.
  let marketManifest: MarketManifest | null = null;
  let marketManifestError: string | undefined;
  let marketCategorySummary: MarketCategorySummary | null = null;
  let marketTopOffenders: MarketTopOffenders | null = null;

  let controller: AbortController | undefined;

  onMount(async () => {
    controller = new AbortController();
    const [dash, market] = await Promise.all([
      fetchDashboard(controller.signal),
      fetchMarketBI(controller.signal),
    ]);

    manifest = dash.manifest;
    manifestError = dash.manifestError;
    operational = dash.views.v_bi_operational as OperationalRow[] | null;
    coverage = dash.views.v_bi_coverage as CoverageRow[] | null;
    unmatched = dash.views.v_bi_unmatched_hotlist as UnmatchedRow[] | null;
    lineage = dash.views.v_bi_lineage_flow as LineageFlowRow[] | null;
    components = dash.views.v_bi_score_components as ScoreComponentRow[] | null;
    quality = dash.views.v_bi_dataset_quality as DatasetQualityRow[] | null;

    marketManifest = market.manifest;
    marketManifestError = market.manifestError;
    marketCategorySummary = market.categorySummary;
    marketTopOffenders = market.topOffenders;

    loaded = true;
  });

  onDestroy(() => {
    controller?.abort();
  });

  function setTab(tab: Tab) {
    activeTab = tab;
  }
</script>

<section class="dashboard" data-testid="dashboard">
  <header class="dashboard-header">
    <h2>{$t('dashboard.title')}</h2>
    <p>{$t('dashboard.subtitle')}</p>
  </header>

  <nav class="tabs" role="tablist" data-testid="dashboard-tabs">
    <button
      role="tab"
      type="button"
      class="tab"
      class:active={activeTab === 'market'}
      aria-selected={activeTab === 'market'}
      on:click={() => setTab('market')}
      data-testid="tab-market"
    >
      {$t('dashboard.tab.market')}
    </button>
    <button
      role="tab"
      type="button"
      class="tab"
      class:active={activeTab === 'observability'}
      aria-selected={activeTab === 'observability'}
      on:click={() => setTab('observability')}
      data-testid="tab-observability"
    >
      {$t('dashboard.tab.observability')}
    </button>
  </nav>

  {#if !loaded}
    <p class="loading" data-testid="dashboard-loading">{$t('dashboard.loading')}</p>
  {:else if activeTab === 'market'}
    <MarketTab
      manifest={marketManifest}
      manifestError={marketManifestError}
      categorySummary={marketCategorySummary}
      topOffenders={marketTopOffenders}
    />
  {:else}
    <ObservabilityTab
      manifest={manifest}
      manifestError={manifestError}
      operational={operational}
      coverage={coverage}
      unmatched={unmatched}
      lineage={lineage}
      components={components}
      quality={quality}
    />
  {/if}
</section>

<style>
  .dashboard { display: grid; gap: 16px; padding: 20px 0; }
  .dashboard-header h2 { margin: 0 0 4px 0; font-size: 20px; }
  .dashboard-header p { margin: 0; color: #475569; font-size: 13px; }
  .tabs {
    display: inline-flex;
    gap: 2px;
    background: #e2e8f0;
    padding: 2px;
    border-radius: 8px;
    width: fit-content;
  }
  .tab {
    font: inherit;
    padding: 6px 14px;
    border: none;
    background: transparent;
    color: #475569;
    border-radius: 6px;
    cursor: pointer;
  }
  .tab:hover { background: #f1f5f9; color: #0f172a; }
  .tab.active { background: #fff; color: #0f172a; box-shadow: 0 0 0 1px #cbd5e1; }
  .loading { color: #94a3b8; font-style: italic; text-align: center; margin: 24px 0; }
</style>
