import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig } from 'vitest/config';

export default defineConfig({
  plugins: [sveltekit()],
  server: { port: 5173, strictPort: false },
  test: {
    environment: 'jsdom',
    // Unit tests only; Playwright e2e specs under tests/e2e/ run via the
    // `e2e` script and are configured in playwright.config.ts.
    include: ['tests/unit/**/*.{test,spec}.ts'],
    setupFiles: ['tests/setup.ts'],
    globals: false,
  },
});
