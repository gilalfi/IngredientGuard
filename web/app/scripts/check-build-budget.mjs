// Enforce the ADR-0001 perf budget on the SvelteKit build output.
//
// Rule: the sum of **gzipped** JavaScript shipped by `vite build` for the
// app shell must be under `BUDGET_BYTES`. Keeping this low is load-bearing
// for the Lighthouse PWA/Perf scores in W8 and for the mobile install
// experience. If the ceiling is intentionally raised, update the constant
// here with a comment in the commit.

import { readFileSync, readdirSync, statSync } from 'node:fs';
import { gzipSync } from 'node:zlib';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const APP_ROOT = join(HERE, '..');
const BUILD = join(APP_ROOT, 'build');

// ADR-0001 W5 acceptance test: "Build output JS < 150 kB gzipped for
// initial route". Enforce 150 kB on total gzipped JS for the shell; W6+
// may add route chunks, so this stays a total ceiling not a per-route one.
const BUDGET_BYTES = 150 * 1024;

function* walk(dir) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    const s = statSync(p);
    if (s.isDirectory()) {
      yield* walk(p);
    } else {
      yield p;
    }
  }
}

if (!statSync(BUILD, { throwIfNoEntry: false })?.isDirectory()) {
  console.error(`check-build-budget: no build dir at ${BUILD}; run \`npm run build\` first.`);
  process.exit(1);
}

let total = 0;
const perFile = [];
for (const path of walk(BUILD)) {
  if (!path.endsWith('.js')) continue;
  const bytes = gzipSync(readFileSync(path)).byteLength;
  total += bytes;
  perFile.push([path.slice(BUILD.length + 1), bytes]);
}

perFile.sort((a, b) => b[1] - a[1]);
for (const [name, bytes] of perFile.slice(0, 10)) {
  console.log(`  ${(bytes / 1024).toFixed(1).padStart(6)} kB  ${name}`);
}
console.log(`Total gzipped JS: ${(total / 1024).toFixed(1)} kB (budget ${BUDGET_BYTES / 1024} kB)`);

if (total > BUDGET_BYTES) {
  console.error(
    `check-build-budget: FAIL — ${total} bytes > ${BUDGET_BYTES} bytes.`,
  );
  process.exit(1);
}
console.log('check-build-budget: OK');
