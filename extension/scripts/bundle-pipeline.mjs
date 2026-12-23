// Copies the Python engine, sample data, README and LICENSE into the extension folder so the packaged
// .vsix is self-contained. Run automatically by `vscode:prepublish`.
import { cpSync, existsSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const ext = join(dirname(fileURLToPath(import.meta.url)), '..');
const root = join(ext, '..');
const bundled = join(ext, 'bundled');

rmSync(bundled, { recursive: true, force: true });
cpSync(join(root, 'pipeline', 'ingredientguard'), join(bundled, 'pipeline', 'ingredientguard'), {
  recursive: true,
  filter: (src) => !src.includes('__pycache__'),
});
cpSync(join(root, 'data', 'samples'), join(bundled, 'data', 'samples'), { recursive: true });
cpSync(join(root, 'LICENSE'), join(ext, 'LICENSE'));
// Relative links (docs/, LICENSE) don't resolve inside a .vsix without a repository URL; keep the text only.
const readme = readFileSync(join(root, 'README.md'), 'utf8').replace(/\[([^\]]+)\]\((?!https?:|#)[^)]+\)/g, '$1');
writeFileSync(join(ext, 'README.md'), readme);
for (const required of ['cli.py', join('locale_tables', 'he.json')]) {
  if (!existsSync(join(bundled, 'pipeline', 'ingredientguard', required))) {
    throw new Error(`bundle incomplete: ${required} missing`);
  }
}
const pkg = JSON.parse(readFileSync(join(ext, 'package.json'), 'utf8'));
if (String(pkg.repository?.url ?? '').includes('YOUR_GITHUB_USERNAME')) {
  console.log('NOTE: package.json repository.url is still a placeholder; set it to your GitHub URL before publishing.');
}
console.log(`Bundled engine and sample data into ${bundled}`);
