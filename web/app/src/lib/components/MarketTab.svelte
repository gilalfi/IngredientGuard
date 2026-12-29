<script lang="ts">
  import { t } from '$lib/i18n';
  import type {
    MarketCategory,
    MarketCategorySummary,
    MarketManifest,
    MarketTopOffenders,
  } from '$lib/api/bi';
  import BarChart from '$lib/charts/BarChart.svelte';

  export let manifest: MarketManifest | null = null;
  export let manifestError: string | undefined = undefined;
  export let categorySummary: MarketCategorySummary | null = null;
  export let topOffenders: MarketTopOffenders | null = null;

  let selectedCategory: string = '__all__';

  $: categories = categorySummary?.categories ?? [];
  $: categoryNames = categories.map((c) => c.category);
  $: filtered =
    selectedCategory === '__all__'
      ? categories
      : categories.filter((c) => c.category === selectedCategory);

  function _tally(acc: Record<string, number>, row: Record<string, number>): Record<string, number> {
    for (const [key, value] of Object.entries(row)) {
      acc[key] = (acc[key] ?? 0) + value;
    }
    return acc;
  }

  $: gradeTotals = filtered.reduce<Record<string, number>>(
    (acc, c) => _tally(acc, c.grade_counts as unknown as Record<string, number>),
    { A: 0, B: 0, C: 0, D: 0, E: 0 },
  );

  $: novaTotals = filtered.reduce<Record<string, number>>(
    (acc, c) => _tally(acc, c.nova_counts as unknown as Record<string, number>),
    { '1': 0, '2': 0, '3': 0, '4': 0 },
  );

  $: gradeRows = Object.entries(gradeTotals)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([label, value]) => ({ label, value }));

  $: novaRows = Object.entries(novaTotals)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([label, value]) => ({ label: `NOVA ${label}`, value }));

  $: prevalenceRows = filtered.flatMap<{ label: string; value: number }>((c) => {
    const totalInCategory = c.product_count || 1;
    return [
      {
        label: `${c.category} — ${$t('market.added_sugar')}`,
        value: Math.round((c.with_added_sugar / totalInCategory) * 100),
      },
      {
        label: `${c.category} — ${$t('market.palm_oil')}`,
        value: Math.round((c.with_palm_oil / totalInCategory) * 100),
      },
    ];
  });

  $: redStickerRows = filtered
    .map((c) => ({ label: c.category, value: c.red_sticker_free_nova_4 }))
    .sort((a, b) => b.value - a.value);

  $: filteredOffenders =
    topOffenders === null
      ? []
      : selectedCategory === '__all__'
        ? topOffenders.offenders
        : topOffenders.offenders.filter((o) => o.category === selectedCategory);
</script>

<section class="market" data-testid="market-tab">
  <header class="market-header">
    <div>
      <h2>{$t('market.title')}</h2>
      <p>{$t('market.subtitle')}</p>
    </div>
    <label class="filter">
      <span>{$t('market.category_filter')}</span>
      <select bind:value={selectedCategory} data-testid="market-category-filter">
        <option value="__all__">{$t('market.all_categories')}</option>
        {#each categoryNames as category}
          <option value={category}>{category}</option>
        {/each}
      </select>
    </label>
  </header>

  {#if manifest}
    <aside class="manifest" data-testid="market-manifest">
      <dl>
        <div>
          <dt>{$t('dashboard.manifest.generated_at')}</dt>
          <dd>{manifest.generated_at}</dd>
        </div>
        <div>
          <dt>{$t('market.manifest.products')}</dt>
          <dd>{manifest.product_count}</dd>
        </div>
        <div>
          <dt>{$t('market.manifest.categories')}</dt>
          <dd>{manifest.category_count}</dd>
        </div>
        <div>
          <dt>{$t('market.manifest.source')}</dt>
          <dd class="mono">{manifest.source}</dd>
        </div>
      </dl>
    </aside>
  {:else}
    <aside class="manifest manifest-missing" data-testid="market-manifest-missing">
      <p>{$t('market.manifest_unavailable')}{manifestError ? ` (${manifestError})` : ''}</p>
    </aside>
  {/if}

  <div class="grid">
    {#if categorySummary === null}
      <p class="panel-unavailable" data-testid="market-summary-unavailable">
        {$t('market.summary_unavailable')}
      </p>
    {:else}
      <BarChart title={$t('market.grade_distribution')} rows={gradeRows} valueFormatter={(v) => `${Math.round(v)}`} />
      <BarChart title={$t('market.nova_distribution')} rows={novaRows} valueFormatter={(v) => `${Math.round(v)}`} />
      <BarChart
        title={$t('market.prevalence_title')}
        rows={prevalenceRows}
        valueFormatter={(v) => `${Math.round(v)}%`}
      />
      <BarChart
        title={$t('market.red_sticker_free')}
        rows={redStickerRows}
        valueFormatter={(v) => `${Math.round(v)}`}
      />
    {/if}

    {#if topOffenders === null}
      <p class="panel-unavailable" data-testid="market-offenders-unavailable">
        {$t('market.offenders_unavailable')}
      </p>
    {:else}
      <figure class="table-figure" data-testid="market-offenders">
        <figcaption>{$t('market.top_offenders')}</figcaption>
        {#if filteredOffenders.length === 0}
          <p class="empty">{$t('market.no_offenders')}</p>
        {:else}
          <table>
            <thead>
              <tr>
                <th>{$t('market.offenders.product')}</th>
                <th>{$t('market.offenders.category')}</th>
                <th class="num">{$t('market.offenders.score')}</th>
                <th class="num">{$t('market.offenders.grade')}</th>
                <th class="num">{$t('market.offenders.nova')}</th>
                <th>{$t('market.offenders.flags')}</th>
              </tr>
            </thead>
            <tbody>
              {#each filteredOffenders as row}
                <tr data-category={row.category}>
                  <td>{row.product_name}</td>
                  <td>{row.category}</td>
                  <td class="num">{row.score}</td>
                  <td class="num" data-grade={row.grade}>{row.grade}</td>
                  <td class="num">{row.nova}</td>
                  <td class="flags">
                    {#if row.flags.length > 0}
                      {row.flags.join(', ')}
                    {:else}
                      —
                    {/if}
                  </td>
                </tr>
              {/each}
            </tbody>
          </table>
        {/if}
      </figure>
    {/if}
  </div>
</section>

<style>
  .market {
    display: grid;
    gap: 20px;
    padding: 20px 0;
  }
  .market-header {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 16px;
    flex-wrap: wrap;
  }
  .market-header h2 {
    margin: 0 0 4px 0;
    font-size: 20px;
  }
  .market-header p {
    margin: 0;
    color: #475569;
    font-size: 13px;
  }
  .filter {
    display: flex;
    gap: 8px;
    align-items: center;
    font-size: 12px;
    color: #475569;
  }
  .filter select {
    font: inherit;
    padding: 4px 8px;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    background: #fff;
  }
  .manifest {
    background: #fff;
    border: 1px solid #e5e7eb;
    border-radius: 8px;
    padding: 10px 12px;
  }
  .manifest dl {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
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
  .manifest-missing {
    color: #991b1b;
    background: #fee2e2;
    border-color: #fca5a5;
  }
  .manifest .mono {
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 11px;
    color: #475569;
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
    grid-column: 1 / -1;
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
  td[data-grade='A'] { color: #065f46; font-weight: 600; }
  td[data-grade='B'] { color: #3f6212; font-weight: 600; }
  td[data-grade='C'] { color: #854d0e; font-weight: 600; }
  td[data-grade='D'] { color: #9a3412; font-weight: 600; }
  td[data-grade='E'] { color: #991b1b; font-weight: 600; }
  .flags { color: #475569; font-size: 11px; }
  .panel-unavailable {
    background: #fef3c7;
    border: 1px solid #fcd34d;
    color: #78350f;
    padding: 12px;
    border-radius: 8px;
    font-size: 13px;
  }
  .empty {
    color: #94a3b8;
    font-style: italic;
    text-align: center;
    margin: 12px 0;
  }
</style>
