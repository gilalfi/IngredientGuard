import '@testing-library/jest-dom/vitest';
// Install a Node-friendly IndexedDB so history_db.test.ts can exercise the
// store without a browser. No-op in environments where indexedDB already
// exists (e.g. real browser runs under Playwright).
import 'fake-indexeddb/auto';
