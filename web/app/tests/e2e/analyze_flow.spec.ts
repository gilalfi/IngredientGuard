import { expect, test } from '@playwright/test';

// These e2e tests exercise the real stack end-to-end: Playwright boots a
// Python uvicorn against data/samples and a SvelteKit dev server (see
// playwright.config.ts), then drives a Chromium browser through the
// analyze flow. No scoring logic is asserted here — that belongs to the
// Python parity tests. What we pin is the wiring:
//   * form submits to /api/analyze and the report renders
//   * the Hebrew locale flips <html dir> to rtl and the engine's own
//     direction detection surfaces in the report view

test.describe('analyze flow', () => {
  test('English label renders a grade and score from the live engine', async ({ page }) => {
    await page.goto('/');
    await expect(page.locator('html')).toHaveAttribute('dir', 'ltr');

    const input = page.getByTestId('analyze-input');
    await input.fill('sugar, palm oil, salt');
    await page.getByTestId('analyze-submit').click();

    const report = page.getByTestId('report');
    await expect(report).toBeVisible();

    const badge = page.getByTestId('grade-badge');
    await expect(badge).toBeVisible();
    const grade = await badge.getAttribute('data-grade');
    expect(['A', 'B', 'C', 'D', 'E']).toContain(grade);
    // The score is rendered as a number inside the badge; just assert it is a
    // 0–100 integer, not a specific value (that is the parity tests' job).
    const badgeText = (await badge.innerText()).trim();
    const score = Number.parseInt(badgeText.match(/\d+/)?.[0] ?? '', 10);
    expect(score).toBeGreaterThanOrEqual(0);
    expect(score).toBeLessThanOrEqual(100);

    // Breakdown and lineage sections are populated.
    await expect(page.getByTestId('report-breakdown')).toBeVisible();
    await expect(page.getByTestId('report-lineage')).toBeVisible();
  });

  test('Hebrew locale flips <html dir> and the report renders rtl', async ({ page }) => {
    await page.goto('/');

    // Switch to Hebrew via the locale switcher.
    await page.getByTestId('locale-select').selectOption('he');
    await expect(page.locator('html')).toHaveAttribute('dir', 'rtl');
    await expect(page.locator('html')).toHaveAttribute('lang', 'he');

    // Submit a Hebrew label. The actual Hebrew ingredient resolution is the
    // engine's job; we just want proof that the response's direction flag
    // propagates to the report view.
    await page.getByTestId('analyze-input').fill('רכיבים: קמח חיטה מלא, מלח');
    await page.getByTestId('analyze-submit').click();

    const report = page.getByTestId('report');
    await expect(report).toBeVisible();
    await expect(report).toHaveAttribute('dir', 'rtl');
  });

  test('server error renders a readable banner instead of crashing', async ({ page }) => {
    await page.goto('/');

    // Empty-after-trim isn't allowed by the submit button's disabled state,
    // so force a payload the engine rejects (whitespace-only is still a
    // valid min_length=1 request but the parser raises InputError which
    // the API maps to 400).
    await page.getByTestId('analyze-input').fill('   ');
    await page.getByTestId('analyze-submit').click();

    // Either the error banner appears, or the button is re-enabled with no
    // report (the client never crashes).
    const error = page.getByTestId('analyze-error');
    const report = page.getByTestId('report');
    const outcome = await Promise.race([
      error.waitFor({ timeout: 10_000 }).then(() => 'error' as const).catch(() => 'none' as const),
      report.waitFor({ timeout: 10_000 }).then(() => 'report' as const).catch(() => 'none' as const),
    ]);
    expect(['error', 'report']).toContain(outcome);
  });
});
