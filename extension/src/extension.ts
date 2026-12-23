import * as vscode from 'vscode';
import { DiagnosticsController } from './diagnosticsController';
import { API_KEY_SECRET, EngineService, showEngineError } from './engineService';
import { extractFromDocument, ExtractedInput } from './input';
import { ReportPanel } from './reportPanel';
import type { Report } from './types';

let lastReport: Report | undefined;

export function activate(context: vscode.ExtensionContext): void {
  const output = vscode.window.createOutputChannel('IngredientGuard');
  const engine = new EngineService(context, output);
  const panel = new ReportPanel(() => void exportReport());
  const diagnostics = new DiagnosticsController(engine, output);

  async function run(input: ExtractedInput | { barcode: string }, editor?: vscode.TextEditor): Promise<void> {
    try {
      const report = await vscode.window.withProgress(
        { location: vscode.ProgressLocation.Notification, title: 'IngredientGuard: analyzing ingredients…' },
        () => engine.analyze(input),
      );
      lastReport = report;
      panel.show(report);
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
      await run({ text, source: 'quick-input', mappable: false, baseOffset: 0 });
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
          await run({ text, source: 'selection', mappable: true, baseOffset: doc.offsetAt(editor.selection.start) }, editor);
          return;
        }
      }
      if (editor) {
        const doc = editor.document;
        const extracted = extractFromDocument(doc.fileName, doc.languageId, doc.getText());
        if (extracted) {
          await run(extracted, editor);
          return;
        }
        if (doc.languageId === 'plaintext' && doc.getText().trim()) {
          await run({ text: doc.getText(), source: 'plain-file', mappable: true, baseOffset: 0 }, editor);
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
        await run({ barcode: barcode.replace(/\s+/g, '') });
      }
    }),

    vscode.commands.registerCommand('ingredientGuard.exportReport', exportReport),

    vscode.commands.registerCommand('ingredientGuard.clearCache', () => {
      const stats = engine.clearCache();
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
  );
}

export function deactivate(): void {
  lastReport = undefined;
}
