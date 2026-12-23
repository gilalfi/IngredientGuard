// Deterministic report cache. Pure Node module (no `vscode` import).
//
// The engine is deterministic for a given (text, dataset, settings, engine code), so a report can be reused
// when all of those are unchanged. The key is a SHA-256 over a canonical JSON of the full request plus
// cheap file signatures (path, size, mtime) of the dataset and the engine package, so editing either
// invalidates entries without hashing file contents.
import { createHash } from 'crypto';
import * as fs from 'fs';
import * as path from 'path';
import type { Report } from './types';

export function canonicalJson(value: unknown): string {
  if (Array.isArray(value)) {
    return `[${value.map(canonicalJson).join(',')}]`;
  }
  if (value && typeof value === 'object') {
    const entries = Object.entries(value as Record<string, unknown>)
      .filter(([, v]) => v !== undefined)
      .sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
    return `{${entries.map(([k, v]) => `${JSON.stringify(k)}:${canonicalJson(v)}`).join(',')}}`;
  }
  return JSON.stringify(value ?? null);
}

const SIGNATURE_EXTENSIONS = new Set(['.json', '.sqlite', '.sqlite3', '.db', '.py']);

/** "path:size:mtime" lines for a file, or for relevant files under a directory (bounded depth). */
export function pathSignature(target: string | undefined, maxDepth = 2): string {
  if (!target) {
    return 'none';
  }
  const lines: string[] = [];
  const visit = (p: string, depth: number) => {
    let st: fs.Stats;
    try {
      st = fs.statSync(p);
    } catch {
      lines.push(`${p}:missing`);
      return;
    }
    if (st.isDirectory()) {
      if (depth > maxDepth || path.basename(p) === '__pycache__') {
        return;
      }
      for (const name of fs.readdirSync(p).sort()) {
        visit(path.join(p, name), depth + 1);
      }
    } else if (depth === 0 || SIGNATURE_EXTENSIONS.has(path.extname(p).toLowerCase())) {
      lines.push(`${p}:${st.size}:${Math.floor(st.mtimeMs)}`);
    }
  };
  visit(target, 0);
  return lines.join('\n');
}

export interface CacheKeyParts {
  request: unknown;
  datasetSignature: string;
  engineSignature: string;
  /** Whether an LLM API key is present (never the key itself). */
  hasApiKey: boolean;
}

export function reportCacheKey(parts: CacheKeyParts): string {
  return createHash('sha256').update(canonicalJson(parts), 'utf8').digest('hex');
}

/** Only fully deterministic or successful results are reused; LLM failures are retried next time. */
export function isCacheable(report: Report): boolean {
  return report.llm.status === 'disabled' || report.llm.status === 'ok';
}

export class ReportCache {
  private readonly entries = new Map<string, Report>();
  private readonly inflight = new Map<string, Promise<Report>>();
  hits = 0;
  misses = 0;

  constructor(private maxEntries = 100) {}

  setMaxEntries(max: number): void {
    this.maxEntries = Math.max(0, Math.floor(max));
    this.evict();
  }

  get size(): number {
    return this.entries.size;
  }

  get(key: string): Report | undefined {
    const report = this.entries.get(key);
    if (report) {
      this.entries.delete(key); // refresh LRU position
      this.entries.set(key, report);
    }
    return report;
  }

  set(key: string, report: Report): void {
    if (this.maxEntries === 0 || !isCacheable(report)) {
      return;
    }
    this.entries.delete(key);
    this.entries.set(key, report);
    this.evict();
  }

  /** Returns a cached report, joins an identical in-flight run, or starts `compute`. */
  async getOrCompute(key: string, compute: () => Promise<Report>): Promise<{ report: Report; cached: boolean }> {
    const hit = this.get(key);
    if (hit) {
      this.hits += 1;
      return { report: hit, cached: true };
    }
    const pending = this.inflight.get(key);
    if (pending) {
      this.hits += 1;
      return { report: await pending, cached: true };
    }
    this.misses += 1;
    const promise = compute();
    this.inflight.set(key, promise);
    try {
      const report = await promise;
      this.set(key, report);
      return { report, cached: false };
    } finally {
      this.inflight.delete(key);
    }
  }

  clear(): void {
    this.entries.clear();
    this.hits = 0;
    this.misses = 0;
  }

  private evict(): void {
    while (this.entries.size > this.maxEntries) {
      const oldest = this.entries.keys().next().value as string;
      this.entries.delete(oldest);
    }
  }
}
