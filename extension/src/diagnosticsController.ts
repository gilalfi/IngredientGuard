import * as vscode from 'vscode';
import { readSettings } from './config';
import { buildDiagnosticSpecs, Severity } from './diagnostics';
import { EngineError } from './engine';
import { EngineService } from './engineService';
import { hoverMarkdown } from './hoverText';
import { extractFromDocument, ExtractedInput, toDocumentOffset } from './input';
import type { Telemetry } from './telemetry/collector';
import { emitUiEvent } from './telemetry/emit';
import type { IngredientRow, Report } from './types';

export interface DiagnosticsTelemetryDeps {
  telemetry: Telemetry;
  sessionId: string;
}

const SEVERITY: Record<Severity, vscode.DiagnosticSeverity> = {
  error: vscode.DiagnosticSeverity.Error,
  warning: vscode.DiagnosticSeverity.Warning,
  information: vscode.DiagnosticSeverity.Information,
  hint: vscode.DiagnosticSeverity.Hint,
};
const DEBOUNCE_MS = 800;

interface CacheEntry {
  version: number;
  input: ExtractedInput;
  report: Report;
}

export class DiagnosticsController implements vscode.Disposable, vscode.HoverProvider {
  private readonly collection = vscode.languages.createDiagnosticCollection('ingredientGuard');
  private readonly cache = new Map<string, CacheEntry>();
  private readonly timers = new Map<string, NodeJS.Timeout>();
  private readonly disposables: vscode.Disposable[] = [];
  private warnedNoPython = false;

  constructor(
    private readonly engine: EngineService,
    private readonly output: vscode.OutputChannel,
    private readonly telemetry: DiagnosticsTelemetryDeps,
  ) {
    this.disposables.push(
      this.collection,
      vscode.workspace.onDidOpenTextDocument((d) => this.schedule(d, 0)),
      vscode.workspace.onDidSaveTextDocument((d) => this.schedule(d, 0)),
      vscode.workspace.onDidChangeTextDocument((e) => this.onChange(e.document)),
      vscode.workspace.onDidCloseTextDocument((d) => this.clear(d.uri)),
      vscode.workspace.onDidChangeConfiguration((e) => {
        if (e.affectsConfiguration('ingredientGuard')) {
          this.refreshVisible();
        }
      }),
    );
    this.refreshVisible();
  }

  private refreshVisible(): void {
    for (const editor of vscode.window.visibleTextEditors) {
      this.schedule(editor.document, 0);
    }
  }

  private onChange(doc: vscode.TextDocument): void {
    const key = doc.uri.toString();
    const cached = this.cache.get(key);
    if (cached && cached.version !== doc.version) {
      this.collection.delete(doc.uri); // offsets are stale
      this.cache.delete(key);
    }
    if (readSettings().diagnostics.runOn === 'type') {
      this.schedule(doc, DEBOUNCE_MS);
    }
  }

  private clear(uri: vscode.Uri): void {
    this.collection.delete(uri);
    this.cache.delete(uri.toString());
  }

  private schedule(doc: vscode.TextDocument, delay: number): void {
    if (doc.uri.scheme !== 'file' && doc.uri.scheme !== 'untitled') {
      return;
    }
    const key = doc.uri.toString();
    clearTimeout(this.timers.get(key));
    this.timers.set(key, setTimeout(() => void this.refresh(doc), delay));
  }

  private async refresh(doc: vscode.TextDocument): Promise<void> {
    const settings = readSettings();
    if (!settings.diagnostics.enabled) {
      this.clear(doc.uri);
      return;
    }
    const input = extractFromDocument(doc.fileName, doc.languageId, doc.getText());
    if (!input || !input.mappable) {
      this.clear(doc.uri);
      return;
    }
    const version = doc.version;
    try {
      const report = await this.engine.analyze(input, { trigger: 'diagnostics' });
      if (doc.version !== version || doc.isClosed) {
        return;
      }
      this.apply(doc, input, report);
      emitUiEvent(this.telemetry.telemetry, this.telemetry.sessionId, 'diag_run', {
        report_fingerprint: report.engine.fingerprint,
        payload: { score: report.score, grade: report.grade },
      });
    } catch (err) {
      this.clear(doc.uri);
      if (err instanceof EngineError && err.kind === 'python-not-found' && !this.warnedNoPython) {
        this.warnedNoPython = true;
        void vscode.window.showWarningMessage(`IngredientGuard diagnostics are paused: ${err.message} ${err.hint ?? ''}`);
      }
      this.output.appendLine(`diagnostics skipped for ${doc.fileName}: ${err instanceof Error ? err.message : String(err)}`);
    }
  }

  apply(doc: vscode.TextDocument, input: ExtractedInput, report: Report): void {
    if (!input.mappable) {
      return;
    }
    const settings = readSettings();
    const specs = buildDiagnosticSpecs(report, {
      flagAddedSugars: settings.profile.flagAddedSugars,
      dairyFreeFocus: settings.profile.dairyFreeFocus,
    });
    const diagnostics = specs.map((s) => {
      const range = new vscode.Range(doc.positionAt(toDocumentOffset(input, s.start)), doc.positionAt(toDocumentOffset(input, s.end)));
      const d = new vscode.Diagnostic(range, s.message, SEVERITY[s.severity]);
      d.source = 'IngredientGuard';
      d.code = s.code;
      return d;
    });
    this.collection.set(doc.uri, diagnostics);
    this.cache.set(doc.uri.toString(), { version: doc.version, input, report });
  }

  provideHover(doc: vscode.TextDocument, position: vscode.Position): vscode.Hover | undefined {
    const cached = this.cache.get(doc.uri.toString());
    if (!cached || cached.version !== doc.version) {
      return undefined;
    }
    const offset = doc.offsetAt(position);
    const { input, report } = cached;
    let hit: IngredientRow | undefined;
    for (const row of report.ingredients) {
      const start = toDocumentOffset(input, row.start);
      const end = toDocumentOffset(input, row.end);
      if (offset >= start && offset < end && (!hit || row.depth >= hit.depth)) {
        hit = row;
      }
    }
    if (!hit) {
      return undefined;
    }
    const range = new vscode.Range(doc.positionAt(toDocumentOffset(input, hit.start)), doc.positionAt(toDocumentOffset(input, hit.end)));
    emitUiEvent(this.telemetry.telemetry, this.telemetry.sessionId, 'hover_shown', {
      report_fingerprint: cached.report.engine.fingerprint,
    });
    return new vscode.Hover(new vscode.MarkdownString(hoverMarkdown(hit)), range);
  }

  dispose(): void {
    for (const t of this.timers.values()) {
      clearTimeout(t);
    }
    vscode.Disposable.from(...this.disposables).dispose();
  }
}
