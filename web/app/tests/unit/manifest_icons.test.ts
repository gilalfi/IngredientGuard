import { describe, expect, it } from 'vitest';
import { existsSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const APP_ROOT = join(__dirname, '..', '..');
const STATIC = join(APP_ROOT, 'static');
const MANIFEST_PATH = join(STATIC, 'manifest.webmanifest');

describe('PWA webmanifest', () => {
  const manifest = JSON.parse(readFileSync(MANIFEST_PATH, 'utf-8'));

  it('declares at least one maskable icon', () => {
    const maskable = (manifest.icons ?? []).filter(
      (i: { purpose?: string }) => typeof i.purpose === 'string' && i.purpose.includes('maskable'),
    );
    expect(maskable.length).toBeGreaterThanOrEqual(1);
  });

  it('every declared icon file actually exists under static/', () => {
    for (const icon of manifest.icons ?? []) {
      const rel = (icon.src as string).replace(/^\//, '');
      expect(existsSync(join(STATIC, rel)), `missing ${rel}`).toBe(true);
    }
  });

  it('start_url + scope anchor the PWA at /', () => {
    expect(manifest.start_url).toBe('/');
    expect(manifest.scope).toBe('/');
  });

  it('display = standalone (installable PWA)', () => {
    expect(manifest.display).toBe('standalone');
  });

  it('theme_color + background_color are valid hex colours', () => {
    const hex = /^#[0-9a-fA-F]{6}$/;
    expect(manifest.theme_color).toMatch(hex);
    expect(manifest.background_color).toMatch(hex);
  });
});
