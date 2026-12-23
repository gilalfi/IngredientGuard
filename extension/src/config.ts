import * as vscode from 'vscode';

export interface Settings {
  pythonPath: string;
  pipelinePath: string;
  datasetPath: string;
  matchThreshold: number;
  profile: {
    preferMinimallyProcessed: boolean;
    flagAddedSugars: boolean;
    dairyFreeFocus: boolean;
    strictness: 'relaxed' | 'balanced' | 'strict';
  };
  showAlternatives: boolean;
  labelLocale: string;
  cache: { enabled: boolean; maxEntries: number };
  diagnostics: { enabled: boolean; runOn: 'save' | 'type' };
  engineTimeoutMs: number;
  llm: { provider: 'none' | 'ollama' | 'openai'; endpoint: string; model: string; timeoutMs: number };
}

export function readSettings(): Settings {
  const c = vscode.workspace.getConfiguration('ingredientGuard');
  const threshold = c.get<number>('matchThreshold', 0.86);
  return {
    pythonPath: c.get<string>('pythonPath', ''),
    pipelinePath: c.get<string>('pipelinePath', ''),
    datasetPath: c.get<string>('datasetPath', ''),
    matchThreshold: Math.min(1, Math.max(0.5, Number.isFinite(threshold) ? threshold : 0.86)),
    profile: {
      preferMinimallyProcessed: c.get<boolean>('healthProfile.preferMinimallyProcessed', true),
      flagAddedSugars: c.get<boolean>('healthProfile.flagAddedSugars', true),
      dairyFreeFocus: c.get<boolean>('healthProfile.dairyFreeFocus', false),
      strictness: c.get<Settings['profile']['strictness']>('healthProfile.strictness', 'balanced'),
    },
    showAlternatives: c.get<boolean>('showAlternatives', true),
    labelLocale: c.get<string>('labelLocale', 'auto'),
    cache: {
      enabled: c.get<boolean>('cache.enabled', true),
      maxEntries: Math.max(0, c.get<number>('cache.maxEntries', 100)),
    },
    diagnostics: {
      enabled: c.get<boolean>('diagnostics.enabled', true),
      runOn: c.get<'save' | 'type'>('diagnostics.runOn', 'save'),
    },
    engineTimeoutMs: Math.max(2000, c.get<number>('engineTimeoutMs', 20000)),
    llm: {
      provider: c.get<Settings['llm']['provider']>('llm.provider', 'none'),
      endpoint: c.get<string>('llm.endpoint', ''),
      model: c.get<string>('llm.model', ''),
      timeoutMs: Math.max(500, c.get<number>('llm.timeoutMs', 8000)),
    },
  };
}
