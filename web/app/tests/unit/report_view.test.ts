import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/svelte';
import ReportView from '../../src/lib/components/Report.svelte';
import { locale, DEFAULT_LOCALE } from '../../src/lib/i18n';
import { HEBREW_REPORT, SAMPLE_REPORT } from '../fixtures/report';

beforeEach(() => {
  locale.set(DEFAULT_LOCALE);
});

afterEach(() => {
  locale.set(DEFAULT_LOCALE);
});

describe('Report component', () => {
  it('renders grade, score, alerts, breakdown and lineage from the API payload', () => {
    render(ReportView, { props: { report: SAMPLE_REPORT } });

    const badge = screen.getByTestId('grade-badge');
    expect(badge).toHaveAttribute('data-grade', 'E');
    expect(badge.textContent).toContain('32');

    const alerts = screen.getByTestId('report-alerts');
    expect(alerts.textContent).toContain('sugar');

    const breakdown = screen.getByTestId('report-breakdown');
    expect(breakdown.textContent).toContain('Added sugars');
    const disabledRow = breakdown.querySelector('tr[data-component-key="dairy"]');
    expect(disabledRow).not.toBeNull();
    expect(disabledRow!.classList.contains('disabled')).toBe(true);

    const lineage = screen.getByTestId('report-lineage');
    expect(lineage.textContent).toContain('palm oil');
    const unmatched = lineage.querySelector('tr[data-status="UNMATCHED"]');
    expect(unmatched).not.toBeNull();
    // Nearest-candidate hint is rendered for unmatched rows.
    expect(unmatched!.textContent).toContain('borax');
  });

  it('propagates direction=rtl from the report payload', () => {
    locale.set('he');
    render(ReportView, { props: { report: HEBREW_REPORT } });
    const node = screen.getByTestId('report');
    expect(node.getAttribute('dir')).toBe('rtl');
  });

  it('coverage percentage renders rounded', () => {
    const quartered = {
      ...SAMPLE_REPORT,
      summary: { ...SAMPLE_REPORT.summary, coverage: 0.666 },
    };
    render(ReportView, { props: { report: quartered } });
    const meta = screen.getByTestId('report-meta');
    expect(meta.textContent).toContain('67%');
  });

  it('shows fingerprint abbreviated with full value in title', () => {
    render(ReportView, { props: { report: SAMPLE_REPORT } });
    const meta = screen.getByTestId('report-meta');
    const fingerprint = meta.querySelector('dd.mono');
    expect(fingerprint).not.toBeNull();
    expect(fingerprint!.textContent!.length).toBeLessThan(SAMPLE_REPORT.engine.fingerprint.length);
    expect(fingerprint!.getAttribute('title')).toBe(SAMPLE_REPORT.engine.fingerprint);
  });
});
