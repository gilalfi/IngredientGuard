import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/svelte';
import MarketTab from '../../src/lib/components/MarketTab.svelte';
import {
  MARKET_CATEGORY_SUMMARY,
  MARKET_MANIFEST,
  MARKET_TOP_OFFENDERS,
} from '../fixtures/market';

describe('<MarketTab>', () => {
  it('renders manifest, both charts and the offenders table from fixture data', () => {
    const { container } = render(MarketTab, {
      props: {
        manifest: MARKET_MANIFEST,
        categorySummary: MARKET_CATEGORY_SUMMARY,
        topOffenders: MARKET_TOP_OFFENDERS,
      },
    });
    expect(screen.getByTestId('market-manifest')).toBeInTheDocument();
    // At least four bar-chart figures (grade, nova, prevalence, red-sticker-free).
    const bars = container.querySelectorAll('[data-testid="bar-chart"]');
    expect(bars.length).toBeGreaterThanOrEqual(4);
    // Table lists both offenders in the default (all-categories) view.
    const table = screen.getByTestId('market-offenders');
    expect(table.textContent).toContain('Soda X');
    expect(table.textContent).toContain('Snack Y');
  });

  it('shows a manifest-missing banner when manifest is null', () => {
    render(MarketTab, {
      props: {
        manifest: null,
        manifestError: 'HTTP 404',
        categorySummary: MARKET_CATEGORY_SUMMARY,
        topOffenders: MARKET_TOP_OFFENDERS,
      },
    });
    expect(screen.getByTestId('market-manifest-missing')).toBeInTheDocument();
    expect(screen.getByTestId('market-manifest-missing').textContent).toContain('404');
  });

  it('shows a per-panel fallback when a snapshot is missing', () => {
    render(MarketTab, {
      props: {
        manifest: MARKET_MANIFEST,
        categorySummary: null,
        topOffenders: null,
      },
    });
    expect(screen.getByTestId('market-summary-unavailable')).toBeInTheDocument();
    expect(screen.getByTestId('market-offenders-unavailable')).toBeInTheDocument();
  });

  it('category filter narrows offenders to the selected category', async () => {
    render(MarketTab, {
      props: {
        manifest: MARKET_MANIFEST,
        categorySummary: MARKET_CATEGORY_SUMMARY,
        topOffenders: MARKET_TOP_OFFENDERS,
      },
    });
    const select = screen.getByTestId('market-category-filter') as HTMLSelectElement;
    await fireEvent.change(select, { target: { value: 'snacks' } });
    const table = screen.getByTestId('market-offenders');
    expect(table.textContent).toContain('Snack Y');
    expect(table.textContent).not.toContain('Soda X');
  });

  it('never renders raw_text / normalized_text if a server regression leaks them', () => {
    const polluted = structuredClone(MARKET_TOP_OFFENDERS);
    (polluted.offenders[0] as unknown as Record<string, unknown>).raw_text = 'LEAKED_RAW';
    (polluted.offenders[0] as unknown as Record<string, unknown>).normalized_text = 'LEAKED_NORM';
    const { container } = render(MarketTab, {
      props: {
        manifest: MARKET_MANIFEST,
        categorySummary: MARKET_CATEGORY_SUMMARY,
        topOffenders: polluted,
      },
    });
    expect(container.innerHTML).not.toContain('LEAKED_RAW');
    expect(container.innerHTML).not.toContain('LEAKED_NORM');
  });
});
