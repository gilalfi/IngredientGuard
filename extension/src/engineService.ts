import * as fs from 'fs';
import * as path from 'path';
import * as vscode from 'vscode';
import { pathSignature, ReportCache, reportCacheKey } from './cache';
import { readSettings, Settings } from './config';
import { defaultPythonCommands, EngineError, EngineRequest, runEngine } from './engine';
import type { ExtractedInput } from './input';
import type { Report } from './types';

export const API_KEY_SECRET = 'ingredientGuard.llmApiKey';

export class EngineService {
  private readonly cache = new ReportCache();

  constructor(private readonly context: vscode.ExtensionContext, private readonly output: vscode.OutputChannel) {}

  clearCache(): { hits: number; misses: number; entries: number } {
    const stats = { hits: this.cache.hits, misses: this.cache.misses, entries: this.cache.size };
    this.cache.clear();
    return stats;
  }

  private firstExisting(candidates: string[]): string | undefined {
    return candidates.find((p) => fs.existsSync(p));
  }

  private resolveUserPath(value: string): string {
    const folder = vscode.workspace.workspaceFolders?.[0]?.uri.fsPath;
    const expanded = folder ? value.replace(/\$\{workspaceFolder\}/g, folder) : value;
    return path.isAbsolute(expanded) || !folder ? expanded : path.join(folder, expanded);
  }

  pipelinePath(settings: Settings): string {
    if (settings.pipelinePath) {
      return this.resolveUserPath(settings.pipelinePath);
    }
    const ext = this.context.extensionPath;
    return (
      this.firstExisting([path.join(ext, 'bundled', 'pipeline'), path.join(ext, '..', 'pipeline')]) ??
      path.join(ext, 'bundled', 'pipeline')
    );
  }

  datasetPath(settings: Settings): string | undefined {
    if (settings.datasetPath) {
      return this.resolveUserPath(settings.datasetPath);
    }
    const ext = this.context.extensionPath;
    return this.firstExisting([path.join(ext, 'bundled', 'data', 'samples'), path.join(ext, '..', 'data', 'samples')]);
  }

  async analyze(input: ExtractedInput | { barcode: string }): Promise<Report> {
    const settings = readSettings();
    const request: EngineRequest = {
      dataset: this.datasetPath(settings),
      threshold: settings.matchThreshold,
      profile: settings.profile,
      llm: {
        provider: settings.llm.provider,
        endpoint: settings.llm.endpoint || undefined,
        model: settings.llm.model || undefined,
        timeout_ms: settings.llm.timeoutMs,
      },
      alternatives: settings.showAlternatives,
      locale: settings.labelLocale,
    };
    if ('barcode' in input) {
      request.barcode = input.barcode;
    } else {
      request.text = input.text;
      request.source = input.source;
      request.product = input.product;
    }
    const apiKey = settings.llm.provider === 'none' ? undefined : await this.context.secrets.get(API_KEY_SECRET);
    const pipelinePath = this.pipelinePath(settings);
    const run = () =>
      runEngine(request, {
        pythonCommands: defaultPythonCommands(settings.pythonPath),
        pipelinePath,
        timeoutMs: settings.engineTimeoutMs,
        env: apiKey ? { INGREDIENTGUARD_LLM_API_KEY: apiKey } : undefined,
      });
    const started = Date.now();
    try {
      let report: Report;
      let cached = false;
      // Barcode lookups depend on a remote database, so they are never cached.
      if (settings.cache.enabled && !('barcode' in input)) {
        this.cache.setMaxEntries(settings.cache.maxEntries);
        const key = reportCacheKey({
          request,
          datasetSignature: pathSignature(request.dataset),
          engineSignature: pathSignature(path.join(pipelinePath, 'ingredientguard')),
          hasApiKey: !!apiKey,
        });
        ({ report, cached } = await this.cache.getOrCompute(key, run));
      } else {
        report = await run();
      }
      this.output.appendLine(
        `[${new Date().toISOString()}] ${report.input.source}: score ${report.score} (${report.grade}), ` +
          `${report.summary.total} ingredients, ${report.summary.unmatched} unmatched, llm=${report.llm.status}, ` +
          `${cached ? 'cache hit' : 'engine run'}, ${Date.now() - started} ms`,
      );
      return report;
    } catch (err) {
      const e = err instanceof EngineError ? err : new EngineError('engine', String(err));
      this.output.appendLine(`[${new Date().toISOString()}] error (${e.kind}): ${e.message}${e.hint ? ` | hint: ${e.hint}` : ''}`);
      throw e;
    }
  }
}

export async function showEngineError(err: unknown): Promise<void> {
  const e = err instanceof EngineError ? err : new EngineError('engine', String(err));
  const actions = e.kind === 'python-not-found' || e.kind === 'bad-output' ? ['Open Settings'] : [];
  const choice = await vscode.window.showErrorMessage(`IngredientGuard: ${e.message}${e.hint ? ` ${e.hint}` : ''}`, ...actions);
  if (choice === 'Open Settings') {
    await vscode.commands.executeCommand('workbench.action.openSettings', 'ingredientGuard');
  }
}
