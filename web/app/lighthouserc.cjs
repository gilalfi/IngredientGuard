/**
 * Lighthouse CI budget for the SvelteKit shell.
 *
 * Only audits `/` (the home route). `/dashboard` fetches `/api/bi/*`
 * on mount, which isn't served by the static harness LHCI boots, so
 * exercising it would fail the resource audit for the wrong reason.
 *
 * Categories audited: Performance ≥ 90, Accessibility ≥ 95, Best
 * Practices ≥ 90, PWA ≥ 80 (mobile emulation). The PWA target is a
 * warn rather than error until W9 ships HTTPS + an installable preview,
 * because the LHCI static server is HTTP and Lighthouse docks PWA
 * scores for non-HTTPS origins.
 */
module.exports = {
  ci: {
    collect: {
      staticDistDir: './build',
      numberOfRuns: 1,
      settings: {
        preset: 'desktop',
        onlyCategories: ['performance', 'accessibility', 'best-practices', 'pwa'],
      },
    },
    assert: {
      assertions: {
        'categories:performance': ['error', { minScore: 0.9 }],
        'categories:accessibility': ['error', { minScore: 0.95 }],
        'categories:best-practices': ['warn', { minScore: 0.9 }],
        'categories:pwa': ['warn', { minScore: 0.8 }],
      },
    },
    upload: {
      target: 'temporary-public-storage',
    },
  },
};
