import { beforeEach, describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/svelte';
import ReportView from '../../src/lib/components/Report.svelte';
import { locale, DEFAULT_LOCALE } from '../../src/lib/i18n';
import { SAMPLE_REPORT } from '../fixtures/report';
import type { Report } from '../../src/lib/api/types';

beforeEach(() => {
  locale.set(DEFAULT_LOCALE);
});

describe('Report alternatives + MoH', () => {
  it('renders the alternatives block when tips or products are present', () => {
    const report: Report = {
      ...SAMPLE_REPORT,
      alternatives: {
        tips: [
          { tip: 'Swap palm oil for olive oil', reason: 'cold-pressed, NOVA 1' },
          { tip: 'Pick a whole-grain cracker' },
        ],
        products: [
          { name: 'Oat & Honey Biscuits', score: 92, grade: 'A', category: 'cookie' },
          { name: 'Date & Almond Cookies', score: 100, grade: 'A' },
        ],
      },
    };
    render(ReportView, { props: { report } });
    const section = screen.getByTestId('report-alternatives');
    expect(section.textContent).toContain('Swap palm oil for olive oil');
    expect(section.textContent).toContain('cold-pressed, NOVA 1');
    const tips = screen.getByTestId('report-alternatives-tips');
    expect(tips.children).toHaveLength(2);
    const products = screen.getByTestId('report-alternatives-products');
    expect(products.children).toHaveLength(2);
    expect(products.textContent).toContain('Oat & Honey Biscuits');
    expect(products.querySelector('[data-grade="A"]')).not.toBeNull();
  });

  it('omits the alternatives block entirely when tips + products are both empty', () => {
    const report: Report = {
      ...SAMPLE_REPORT,
      alternatives: { tips: [], products: [] },
    };
    render(ReportView, { props: { report } });
    expect(screen.queryByTestId('report-alternatives')).toBeNull();
  });

  it('renders MoH labels with nutrient, value, and threshold', () => {
    const report: Report = {
      ...SAMPLE_REPORT,
      moh_labels: [
        { nutrient: 'sugar', threshold_g_100: 22.5, value_g_100: 30.2 },
        { nutrient: 'saturated_fat', threshold_g_100: 5.0, value_g_100: 8.4 },
      ],
    };
    render(ReportView, { props: { report } });
    const section = screen.getByTestId('report-moh-labels');
    expect(section.textContent).toContain('30.20');
    expect(section.textContent).toContain('8.40');
    expect(section.textContent).toContain('22.5');
    const rows = section.querySelectorAll('.moh-row');
    expect(rows).toHaveLength(2);
    expect(rows[0].getAttribute('data-nutrient')).toBe('sugar');
    expect(rows[1].getAttribute('data-nutrient')).toBe('saturated_fat');
  });

  it('omits the MoH block when moh_labels is absent or empty', () => {
    render(ReportView, { props: { report: SAMPLE_REPORT } });
    expect(screen.queryByTestId('report-moh-labels')).toBeNull();
    const withEmpty: Report = { ...SAMPLE_REPORT, moh_labels: [] };
    render(ReportView, { props: { report: withEmpty } });
    expect(screen.queryByTestId('report-moh-labels')).toBeNull();
  });
});
