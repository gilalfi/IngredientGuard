import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/svelte';
import LineChart from '../../src/lib/charts/LineChart.svelte';
import BarChart from '../../src/lib/charts/BarChart.svelte';

describe('LineChart', () => {
  it('renders one dot per point and a connecting path', () => {
    const { container } = render(LineChart, {
      props: {
        title: 'Analyses',
        points: [
          { x: 'Mon', y: 1 },
          { x: 'Tue', y: 4 },
          { x: 'Wed', y: 2 },
        ],
      },
    });
    expect(container.querySelectorAll('circle.dot')).toHaveLength(3);
    const path = container.querySelector('path.series');
    expect(path).not.toBeNull();
    // Path should have two L-commands (M + L + L).
    expect(path!.getAttribute('d')!.match(/L/g)).toHaveLength(2);
  });

  it('shows an empty state when there are no points', () => {
    render(LineChart, { props: { title: 'Analyses', points: [] } });
    expect(screen.getByTestId('line-chart-empty')).toBeInTheDocument();
  });

  it('places the title in the figcaption', () => {
    render(LineChart, {
      props: {
        title: 'Cache hit rate',
        points: [{ x: 'Mon', y: 0.5 }],
      },
    });
    expect(screen.getByTestId('line-chart').textContent).toContain('Cache hit rate');
  });
});

describe('BarChart', () => {
  it('renders one bar per row with label + value text', () => {
    const { container } = render(BarChart, {
      props: {
        title: 'Components',
        rows: [
          { label: 'added_sugars', value: -25 },
          { label: 'whole_foods', value: 3.1 },
        ],
      },
    });
    const bars = container.querySelectorAll('rect.bar');
    expect(bars).toHaveLength(2);
    // Negative values should get the bar-neg modifier class.
    expect(bars[0].classList.contains('bar-neg')).toBe(true);
    expect(bars[1].classList.contains('bar-neg')).toBe(false);
    // Labels appear as text nodes.
    expect(container.textContent).toContain('added_sugars');
    expect(container.textContent).toContain('whole_foods');
  });

  it('shows an empty state when there are no rows', () => {
    render(BarChart, { props: { title: 'Components', rows: [] } });
    expect(screen.getByTestId('bar-chart-empty')).toBeInTheDocument();
  });

  it('uses a caller-supplied value formatter', () => {
    const { container } = render(BarChart, {
      props: {
        title: 'Occurrences',
        rows: [{ label: 'h1', value: 42 }],
        valueFormatter: (v: number) => `${v}×`,
      },
    });
    expect(container.textContent).toContain('42×');
  });
});
