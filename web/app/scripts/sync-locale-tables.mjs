// Sync `pipeline/ingredientguard/locale_tables/*.json` into
// `src/lib/i18n/locale-tables/`.
//
// The pipeline copy is the canonical source of truth for Hebrew ingredient
// terms. The frontend never edits the destination directly — it is
// gitignored and regenerated before every test and build (`pretest` /
// `prebuild` hooks in package.json). If the sync fails we exit non-zero so
// CI stays honest about the invariant.

import { cpSync, existsSync, mkdirSync, readdirSync, rmSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const APP_ROOT = join(HERE, '..');
const REPO_ROOT = join(APP_ROOT, '..', '..');
const SRC = join(REPO_ROOT, 'pipeline', 'ingredientguard', 'locale_tables');
const DST = join(APP_ROOT, 'src', 'lib', 'i18n', 'locale-tables');

if (!existsSync(SRC)) {
  console.error(`sync-locale-tables: source not found: ${SRC}`);
  process.exit(1);
}

rmSync(DST, { recursive: true, force: true });
mkdirSync(DST, { recursive: true });

const files = readdirSync(SRC).filter((name) => name.endsWith('.json'));
if (files.length === 0) {
  console.error(`sync-locale-tables: no .json files under ${SRC}`);
  process.exit(1);
}
for (const name of files) {
  cpSync(join(SRC, name), join(DST, name));
}
console.log(`sync-locale-tables: wrote ${files.length} file(s) to ${DST}`);
