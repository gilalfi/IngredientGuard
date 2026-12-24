<script lang="ts">
  import { autoDomain, formatNumber, linearScale } from './scale';

  export let title: string;
  export let points: Array<{ x: string; y: number }> = [];
  export let width = 480;
  export let height = 200;
  export let yLabel = '';

  const pad = { left: 44, right: 12, top: 16, bottom: 28 };

  $: innerW = width - pad.left - pad.right;
  $: innerH = height - pad.top - pad.bottom;
  $: ys = points.map((p) => p.y).filter((v) => Number.isFinite(v));
  $: yDomain = autoDomain(ys);
  $: yScale = linearScale(yDomain, [pad.top + innerH, pad.top]);
  $: xStep = points.length > 1 ? innerW / (points.length - 1) : 0;
  $: pathD = points
    .map((p, i) => {
      const x = pad.left + i * xStep;
      const y = yScale(p.y);
      return `${i === 0 ? 'M' : 'L'}${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(' ');
</script>

<figure class="line-chart" data-testid="line-chart" data-title={title}>
  <figcaption>
    {title}{#if yLabel}<small> · {yLabel}</small>{/if}
  </figcaption>
  {#if points.length === 0}
    <p class="empty" data-testid="line-chart-empty">No data yet.</p>
  {:else}
    <svg viewBox="0 0 {width} {height}" role="img" aria-label={title}>
      <!-- plot box -->
      <rect
        class="plot"
        x={pad.left}
        y={pad.top}
        width={innerW}
        height={innerH}
      />
      <!-- y gridlines + labels -->
      {#each [0, 0.5, 1] as frac}
        {@const value = yDomain[0] + (yDomain[1] - yDomain[0]) * frac}
        {@const y = pad.top + innerH - frac * innerH}
        <line class="grid" x1={pad.left} x2={pad.left + innerW} y1={y} y2={y} />
        <text class="axis" x={pad.left - 6} y={y + 4} text-anchor="end">
          {formatNumber(value)}
        </text>
      {/each}
      <!-- series -->
      <path class="series" d={pathD} fill="none" />
      {#each points as point, i}
        <circle
          class="dot"
          cx={pad.left + i * xStep}
          cy={yScale(point.y)}
          r="2.5"
        />
      {/each}
      <!-- x labels: first, last, a couple in the middle -->
      {#each points as point, i}
        {#if i === 0 || i === points.length - 1 || i % Math.max(1, Math.floor(points.length / 6)) === 0}
          <text
            class="axis"
            x={pad.left + i * xStep}
            y={height - 10}
            text-anchor="middle"
          >
            {point.x}
          </text>
        {/if}
      {/each}
    </svg>
  {/if}
</figure>

<style>
  .line-chart {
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
  figcaption small {
    font-weight: 400;
    color: #64748b;
  }
  svg {
    width: 100%;
    height: auto;
    display: block;
  }
  .plot {
    fill: none;
    stroke: #eaeaea;
  }
  .grid {
    stroke: #f0f0f0;
    stroke-width: 1;
  }
  .series {
    stroke: #2463eb;
    stroke-width: 2;
  }
  .dot {
    fill: #2463eb;
  }
  .axis {
    fill: #64748b;
    font-size: 10px;
  }
  .empty {
    color: #94a3b8;
    font-style: italic;
    margin: 20px 0;
    text-align: center;
  }
</style>
