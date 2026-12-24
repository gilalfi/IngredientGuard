import * as vscode from 'vscode';
import { DiagnosticsController } from './diagnosticsController';
import { API_KEY_SECRET, EngineService, showEngineError } from './engineService';
import { extractFromDocument, ExtractedInput } from './input';
import { ReportPanel } from './reportPanel';
import { createTelemetry, type Telemetry } from './telemetry/collector';
import { emitSessionEnd, emitSessionStart, emitUiEvent } from './telemetry/emit';
import { newUlid } from './telemetry/session';
import type { Report } from './types';

let lastReport: Report | undefined;
let telemetry: Telemetry | undefined;
let telemetrySessionId: string | undefined;

export function activate(context: vscode.ExtensionContext): void {
  const output = vscode.window.createOutputChannel('IngredientGuard');
  const extensionVersion = String(
    (context.extension?.packageJSON as { version?: string } | undefined)?.version ?? '0.1.0',
  );
  const { telemetry: tel, sessionId } = startTelemetry(context, output, extensionVersion);
  telemetry = tel;
  telemetrySessionId = sessionId;
  context.subscriptions.push({
    dispose: () => {
      const current = telemetry;
      if (current && telemetrySessionId) {
        emitSessionEnd(current, telemetrySessionId);
      }
      telemetry = undefined;
      telemetrySessionId = undefined;
      if (current) {
        void current.dispose();
      }
    },
  });

  const ui = (event_type: string, opts?: Parameters<typeof emitUiEvent>[3]) => {
    if (telemetry && telemetrySessionId) {
      emitUiEvent(telemetry, telemetrySessionId, event_type, opts);
    }
  };
  const captureRawText = vscode.workspace
    .getConfiguration('ingredientGuard')
    .get<boolean>('telemetry.captureRawText', false);
  const engine = new EngineService(context, output, {
    telemetry: tel,
    sessionId,
    extensionVersion,
    captureRawText,
  });
  const panel = new ReportPanel(() => void exportReport());
  const diagnostics = new DiagnosticsController(engine, output, {
    telemetry: tel,
    sessionId,
  });

  async function run(
    input: ExtractedInput | { barcode: string },
    trigger: string,
    editor?: vscode.TextEditor,
  ): Promise<void> {
    try {
      const report = await vscode.window.withProgress(
        { location: vscode.ProgressLocation.Notification, title: 'IngredientGuard: analyzing ingredients…' },
        () => engine.analyze(input, { trigger }),
      );
      lastReport = report;
      panel.show(report);
      ui('webview_open', {
        report_fingerprint: report.engine.fingerprint,
        payload: { grade: report.grade, score: report.score },
      });
      if (editor && 'text' in input && input.mappable) {
        diagnostics.apply(editor.document, input, report);
      }
    } catch (err) {
      await showEngineError(err);
    }
  }

  async function quickInput(): Promise<void> {
    const text = await vscode.window.showInputBox({
      title: 'IngredientGuard',
      prompt: 'Paste the ingredient list from the label',
      placeHolder: 'Ingredients: whole grain oats, honey (9%), sea salt',
      ignoreFocusOut: true,
      validateInput: (v) => (v.trim() ? undefined : 'Enter at least one ingredient'),
    });
    if (text) {
      await run({ text, source: 'quick-input', mappable: false, baseOffset: 0 }, 'palette');
    }
  }

  async function exportReport(): Promise<void> {
    if (!lastReport) {
      void vscode.window.showInformationMessage('IngredientGuard: run an analysis first.');
      return;
    }
    const folder = vscode.workspace.workspaceFolders?.[0]?.uri;
    const target = await vscode.window.showSaveDialog({
      defaultUri: folder ? vscode.Uri.joinPath(folder, 'ingredientguard-report.json') : undefined,
      filters: { JSON: ['json'] },
    });
    if (!target) {
      return;
    }
    await vscode.workspace.fs.writeFile(target, Buffer.from(JSON.stringify(lastReport, null, 2), 'utf8'));
    void vscode.window.showInformationMessage(`IngredientGuard: report saved to ${target.fsPath}`);
  }

  context.subscriptions.push(
    output,
    panel,
    diagnostics,
    vscode.languages.registerHoverProvider([{ scheme: 'file' }, { scheme: 'untitled' }], diagnostics),

    vscode.commands.registerCommand('ingredientGuard.analyze', async () => {
      const editor = vscode.window.activeTextEditor;
      if (editor && !editor.selection.isEmpty) {
        const doc = editor.document;
        const text = doc.getText(editor.selection);
        if (text.trim()) {
          await run({ text, source: 'selection', mappable: true, baseOffset: doc.offsetAt(editor.selection.start) }, 'palette', editor);
          return;
        }
      }
      if (editor) {
        const doc = editor.document;
        const extracted = extractFromDocument(doc.fileName, doc.languageId, doc.getText());
        if (extracted) {
          await run(extracted, 'palette', editor);
          return;
        }
        if (doc.languageId === 'plaintext' && doc.getText().trim()) {
          await run({ text: doc.getText(), source: 'plain-file', mappable: true, baseOffset: 0 }, 'palette', editor);
          return;
        }
      }
      await quickInput();
    }),

    vscode.commands.registerCommand('ingredientGuard.analyzeQuickInput', quickInput),

    vscode.commands.registerCommand('ingredientGuard.analyzeBarcode', async () => {
      const barcode = await vscode.window.showInputBox({
        title: 'IngredientGuard',
        prompt: 'Barcode (EAN/UPC). Looked up on Open Food Facts; requires network access.',
        validateInput: (v) => (/^\d{8,14}$/.test(v.replace(/\s+/g, '')) ? undefined : 'Enter 8–14 digits'),
      });
      if (barcode) {
        await run({ barcode: barcode.replace(/\s+/g, '') }, 'palette');
      }
    }),

    vscode.commands.registerCommand('ingredientGuard.exportReport', async () => {
      await exportReport();
      ui('export_json', { report_fingerprint: lastReport?.engine.fingerprint });
    }),

    vscode.commands.registerCommand('ingredientGuard.clearCache', () => {
      const stats = engine.clearCache();
      ui('clear_cache', { payload: { entries: stats.entries, hits: stats.hits, misses: stats.misses } });
      void vscode.window.showInformationMessage(
        `IngredientGuard: cleared ${stats.entries} cached report(s) (${stats.hits} hits / ${stats.misses} misses this session).`,
      );
    }),

    vscode.commands.registerCommand('ingredientGuard.setApiKey', async () => {
      const key = await vscode.window.showInputBox({
        title: 'IngredientGuard: LLM API key',
        prompt: 'Stored in VS Code SecretStorage and passed to the engine via environment variable only.',
        password: true,
        ignoreFocusOut: true,
      });
      if (key) {
        await context.secrets.store(API_KEY_SECRET, key.trim());
        void vscode.window.showInformationMessage('IngredientGuard: API key saved.');
      }
    }),

    vscode.commands.registerCommand('ingredientGuard.clearApiKey', async () => {
      await context.secrets.delete(API_KEY_SECRET);
      void vscode.window.showInformationMessage('IngredientGuard: API key removed.');
    }),

    vscode.commands.registerCommand('ingredientGuard.openBiDashboard', async () => {
      if (!isTelemetryEnabled()) {
        await promptEnableTelemetry('open the BI dashboard');
        return;
      }
      void vscode.window.showInformationMessage(
        'IngredientGuard: the BI dashboard is not yet implemented. Telemetry will be collected into ' +
          `${telemetryStorePath(context)} once the sidecar is wired in.`,
      );
    }),

    vscode.commands.registerCommand('ingredientGuard.clearTelemetry', async () => {
      if (!isTelemetryEnabled()) {
        await promptEnableTelemetry('clear telemetry');
        return;
      }
      const confirm = await vscode.window.showWarningMessage(
        `IngredientGuard: delete all telemetry at ${telemetryStorePath(context)}? Dataset snapshots are preserved so future lineage joins still work.`,
        { modal: true },
        'Delete',
      );
      if (confirm !== 'Delete') {
        return;
      }
      if (telemetry) {
        telemetry.sendControl({ command: 'reset' });
        ui('clear_telemetry');
        void vscode.window.showInformationMessage('IngredientGuard: telemetry cleared.');
      } else {
        void vscode.window.showInformationMessage(
          'IngredientGuard: telemetry sidecar is not running; nothing to clear.',
        );
      }
    }),

    vscode.commands.registerCommand('ingredientGuard.exportTelemetry', async () => {
      if (!isTelemetryEnabled()) {
        await promptEnableTelemetry('export telemetry');
        return;
      }
      void vscode.window.showInformationMessage(
        'IngredientGuard: telemetry export is not yet implemented. Planned source: ' +
          `${telemetryStorePath(context)}.`,
      );
    }),
  );
}

function isTelemetryEnabled(): boolean {
  return vscode.workspace.getConfiguration('ingredientGuard').get<boolean>('telemetry.enabled', false);
}

function telemetryStorePath(context: vscode.ExtensionContext): string {
  const configured = vscode.workspace
    .getConfiguration('ingredientGuard')
    .get<string>('telemetry.storePath', '')
    .trim();
  if (configured) {
    return configured;
  }
  return vscode.Uri.joinPath(context.globalStorageUri, 'telemetry.sqlite').fsPath;
}

async function promptEnableTelemetry(action: string): Promise<void> {
  const choice = await vscode.window.showInformationMessage(
    `IngredientGuard: telemetry is off, so there is nothing to ${action}.`,
    'Open Settings',
  );
  if (choice === 'Open Settings') {
    await vscode.commands.executeCommand('workbench.action.openSettings', 'ingredientGuard.telemetry');
  }
}

export function deactivate(): void {
  lastReport = undefined;
}

function startTelemetry(
  context: vscode.ExtensionContext,
  output: vscode.OutputChannel,
  extensionVersion: string,
): { telemetry: Telemetry; sessionId: string } {
  const config = vscode.workspace.getConfiguration('ingredientGuard');
  const enabled = config.get<boolean>('telemetry.enabled', false);
  const configuredPath = (config.get<string>('telemetry.storePath', '') ?? '').trim();
  const storePath = configuredPath || vscode.Uri.joinPath(context.globalStorageUri, 'telemetry.sqlite').fsPath;
  const pythonSetting = config.get<string>('pythonPath', '') ?? '';
  const pythonCommand = pythonSetting.trim() || (process.platform === 'win32' ? 'python' : 'python3');
  const configuredPipeline = (config.get<string>('pipelinePath', '') ?? '').trim();
  const bundledPipeline = vscode.Uri.joinPath(context.extensionUri, 'bundled', 'pipeline').fsPath;
  const pipelinePath = configuredPipeline || bundledPipeline;
  const retentionDays = Math.max(1, Math.floor(config.get<number>('telemetry.retentionDays', 90)));
  const sessionId = newUlid();
  const telemetry = createTelemetry(
    enabled,
    { pythonCommand, pipelinePath, storePath, retentionDays },
    { appendLine: (line) => output.appendLine(line) },
  );
  emitSessionStart(telemetry, {
    session_id: sessionId,
    extension_version: extensionVersion,
    engine_version: extensionVersion,
    platform: process.platform,
    node_version: process.version,
  });
  return { telemetry, sessionId };
}
