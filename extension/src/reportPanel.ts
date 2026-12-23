import { randomBytes } from 'crypto';
import * as vscode from 'vscode';
import { renderReport } from './report';
import type { Report } from './types';

export class ReportPanel {
  private panel: vscode.WebviewPanel | undefined;

  constructor(private readonly onExport: () => void) {}

  show(report: Report): void {
    if (!this.panel) {
      this.panel = vscode.window.createWebviewPanel('ingredientGuard.report', 'IngredientGuard', vscode.ViewColumn.Beside, {
        enableScripts: true,
        localResourceRoots: [],
        retainContextWhenHidden: false,
      });
      this.panel.onDidDispose(() => (this.panel = undefined));
      this.panel.webview.onDidReceiveMessage((msg: { type?: string }) => {
        if (msg?.type === 'export') {
          this.onExport();
        }
      });
    }
    this.panel.title = `IngredientGuard: ${report.grade} (${report.score})`;
    this.panel.webview.html = renderReport(report, {
      nonce: randomBytes(16).toString('base64'),
      cspSource: this.panel.webview.cspSource,
    });
    this.panel.reveal(vscode.ViewColumn.Beside, true);
  }

  dispose(): void {
    this.panel?.dispose();
  }
}
