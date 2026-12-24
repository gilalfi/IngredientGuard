<script lang="ts">
  import { autoDomain, formatNumber, linearScale } from './scale';

  export let title: string;
  export let rows: Array<{ label: string; value: number }> = [];
  export let width = 480;
  export let height = 240;
  export let valueFormatter: (value: number) => string = formatNumber;

  const pad = { left: 160, right: 32, top: 12, bottom: 20 };

  $: innerW = width - pad.left - pad.right;
  $: innerH = height - pad.top - pad.bottom;
  $: values = rows.map((r) => r.value).filter((v) => Number.isFinite(v));
  $: domain = autoDomain(values);
  $: zeroX = pad.left + linearSpan(domain, innerW, 0);
  $: barH = Math.max(10, rows.length > 0 ? innerH / rows.length - 6 : innerH - 6);
  $: xScale = linearScale(domain, [pad.left, pad.left + innerW]);

  function linearSpan(d: readonly [number, number], w: number, target: number): number {
    const [d0, d1] = d;
    if (d1 === d0) return 0;
    return ((target - d0) / (d1 - d0)) * w;
  }
</script>

<figure class="bar-chart" data-testid="bar-chart" data-title={title}>
  <figcaption>{title}</figcaption>
  {#if rows.length === 0}
    <p class="empty" data-testid="bar-chart-empty">No data yet.</p>
  {:else}
    <svg viewBox="0 0 {width} {height}" role="img" aria-label={title}>
      {#each rows as row, i}
        {@const y = pad.top + i * (barH + 6)}
        {@const barX = row.value >= 0 ? zeroX : xScale(row.value)}
        {@const barW = Math.abs(xScale(row.value) - zeroX)}
        <rect
          class="bar"
          class:bar-neg={row.value < 0}
          x={barX}
          y={y}
          width={barW}
          height={barH}
          data-label={row.label}
          data-value={row.value}
        />
        <text class="bar-label" x={pad.left - 8} y={y + barH / 2 + 4} text-anchor="end">
          {row.label}
        </text>
        <text
          class="bar-value"
          x={row.value >= 0 ? barX + barW + 4 : barX - 4}
          y={y + barH / 2 + 4}
          text-anchor={row.value >= 0 ? 'start' : 'end'}
        >
          {valueFormatter(row.value)}
        </text>
      {/each}
    </svg>
  {/if}
</figure>

<style>
  .bar-chart {
    margin: 0;
    background: #fff;
    border: 1px solid #e5e7eb;
    border-radius: 8px;
    padding: 10px 12px;
  }
  figcaption {
    font-weight: 600;
    font-size: 13px;
    color: #0f172a;
    margin-bottom: 4px;
  }
  svg {
    width: 100%;
    height: auto;
    display: block;
  }
  .bar {
    fill: #2463eb;
  }
  .bar-neg {
    fill: #c43d2f;
  }
  .bar-label {
    fill: #0f172a;
    font-size: 11px;
  }
  .bar-value {
    fill: #475569;
    font-size: 11px;
  }
  .empty {
    color: #94a3b8;
    font-style: italic;
    margin: 20px 0;
    text-align: center;
  }
</style>
