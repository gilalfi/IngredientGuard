import { defineConfig, devices } from '@playwright/test';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { delimiter } from 'node:path';

const HERE = dirname(fileURLToPath(import.meta.url));
const REPO_ROOT = resolve(HERE, '..', '..');
const PIPELINE = resolve(REPO_ROOT, 'pipeline');
const WEB_API = resolve(REPO_ROOT, 'web', 'api');

const API_PORT = 8765;
const APP_PORT = 5173;
const PYTHON = process.env.INGREDIENTGUARD_TEST_PYTHON ?? (process.platform === 'win32' ? 'python' : 'python3');

// Two webServers: a Python uvicorn against the sample dataset and the
// SvelteKit dev server pointing at it via VITE_API_BASE. Playwright boots
// them both before any test, and shuts them down afterwards.
export default defineConfig({
  testDir: './tests/e2e',
  fullyParallel: false,
  workers: 1,
  timeout: 30_000,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['list'], ['github']] : 'list',
  use: {
    baseURL: `http://127.0.0.1:${APP_PORT}`,
    trace: 'retain-on-failure',
  },
  projects: [
    { name: 'chromium', use: { ...devices['Desktop Chrome'] } },
  ],
  webServer: [
    {
      command: `${PYTHON} -m uvicorn app.main:create_app --factory --host 127.0.0.1 --port ${API_PORT}`,
      cwd: WEB_API,
      url: `http://127.0.0.1:${API_PORT}/healthz`,
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
      env: {
        PYTHONPATH: `${PIPELINE}${delimiter}${WEB_API}`,
        INGREDIENTGUARD_WEB_RATE_LIMIT: '10000/minute',
      },
      stdout: 'ignore',
      stderr: 'pipe',
    },
    {
      command: `npm run dev -- --host 127.0.0.1 --port ${APP_PORT}`,
      cwd: HERE,
      url: `http://127.0.0.1:${APP_PORT}`,
      reuseExistingServer: !process.env.CI,
      timeout: 60_000,
      env: {
        VITE_API_BASE: `http://127.0.0.1:${API_PORT}`,
      },
      stdout: 'ignore',
      stderr: 'pipe',
    },
  ],
});
