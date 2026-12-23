// Runs the Python engine as a child process (JSON over stdin/stdout). Pure Node module.
import { spawn } from 'child_process';
import * as path from 'path';
import type { EngineErrorPayload, Report } from './types';

export interface EngineRequest {
  text?: string;
  barcode?: string;
  source?: string;
  product?: { name?: string; category?: string; barcode?: string };
  dataset?: string;
  threshold: number;
  profile: Record<string, unknown>;
  llm: { provider: string; endpoint?: string; model?: string; timeout_ms: number };
  alternatives: boolean;
  /** Label language: "auto" | "en" | "he" (engine-side locale tables). */
  locale?: string;
}

export interface EngineOptions {
  /** Interpreter candidates tried in order until one launches (e.g. ["python3", "python"]). */
  pythonCommands: string[];
  pipelinePath: string;
  timeoutMs: number;
  /** Extra environment (e.g. the LLM API key from SecretStorage). Never passed on the command line. */
  env?: Record<string, string | undefined>;
}

export type EngineErrorKind = 'python-not-found' | 'timeout' | 'engine' | 'bad-output';

export class EngineError extends Error {
  constructor(
    public readonly kind: EngineErrorKind,
    message: string,
    public readonly hint?: string,
    public readonly errorType?: string,
  ) {
    super(message);
    this.name = 'EngineError';
  }
}

const STORE_STUB_MARKERS = ['was not found; run without arguments', 'Microsoft Store'];

export function defaultPythonCommands(setting: string, platform: NodeJS.Platform = process.platform): string[] {
  if (setting.trim()) {
    return [setting.trim()];
  }
  return platform === 'win32' ? ['python', 'py'] : ['python3', 'python'];
}

export async function runEngine(request: EngineRequest, options: EngineOptions): Promise<Report> {
  let lastNotFound: EngineError | undefined;
  for (const cmd of options.pythonCommands) {
    try {
      return await runOnce(cmd, request, options);
    } catch (err) {
      if (err instanceof EngineError && err.kind === 'python-not-found') {
        lastNotFound = err;
        continue;
      }
      throw err;
    }
  }
  throw (
    lastNotFound ??
    new EngineError('python-not-found', 'No Python interpreter configured.', 'Set ingredientGuard.pythonPath.')
  );
}

function runOnce(cmd: string, request: EngineRequest, options: EngineOptions): Promise<Report> {
  return new Promise((resolve, reject) => {
    const existing = process.env.PYTHONPATH;
    const env: NodeJS.ProcessEnv = {
      ...process.env,
      ...options.env,
      PYTHONPATH: existing ? `${options.pipelinePath}${path.delimiter}${existing}` : options.pipelinePath,
      PYTHONIOENCODING: 'utf-8',
      PYTHONUTF8: '1',
    };
    let settled = false;
    const finish = (fn: () => void) => {
      if (!settled) {
        settled = true;
        clearTimeout(timer);
        fn();
      }
    };

    const child = spawn(cmd, ['-m', 'ingredientguard', 'analyze', '--stdin-json'], {
      env,
      windowsHide: true,
      stdio: ['pipe', 'pipe', 'pipe'],
    });
    const stdout: Buffer[] = [];
    const stderr: Buffer[] = [];
    child.stdout.on('data', (d: Buffer) => stdout.push(d));
    child.stderr.on('data', (d: Buffer) => stderr.push(d));

    const timer = setTimeout(() => {
      child.kill();
      finish(() =>
        reject(new EngineError('timeout', `Engine timed out after ${options.timeoutMs} ms.`, 'Increase ingredientGuard.engineTimeoutMs or disable the LLM layer.')),
      );
    }, options.timeoutMs);

    child.on('error', (err: NodeJS.ErrnoException) => {
      finish(() =>
        reject(
          err.code === 'ENOENT'
            ? new EngineError('python-not-found', `Python interpreter '${cmd}' not found.`, 'Install Python 3.10+ or set ingredientGuard.pythonPath.')
            : new EngineError('engine', `Failed to start '${cmd}': ${err.message}`),
        ),
      );
    });

    child.on('close', (code) => {
      const out = Buffer.concat(stdout).toString('utf8').trim();
      const errText = Buffer.concat(stderr).toString('utf8').trim();
      finish(() => {
        if (code === 9009 || STORE_STUB_MARKERS.some((m) => errText.includes(m) || out.includes(m))) {
          reject(new EngineError('python-not-found', `'${cmd}' is not a working Python interpreter.`, 'Set ingredientGuard.pythonPath to a Python 3.10+ executable.'));
          return;
        }
        const lastLine = out.split(/\r?\n/).filter((l) => l.trim()).pop() ?? '';
        let parsed: unknown;
        try {
          parsed = JSON.parse(lastLine);
        } catch {
          const moduleMissing = /No module named '?ingredientguard/.test(errText);
          reject(
            new EngineError(
              'bad-output',
              moduleMissing ? 'The ingredientguard Python package was not found.' : `Engine produced no JSON (exit code ${code}). ${errText.slice(-400)}`,
              moduleMissing ? 'Set ingredientGuard.pipelinePath to the repository\'s pipeline/ folder.' : undefined,
            ),
          );
          return;
        }
        const obj = parsed as { error?: EngineErrorPayload } & Partial<Report>;
        if (obj.error) {
          reject(new EngineError('engine', obj.error.message, obj.error.hint ?? undefined, obj.error.type));
          return;
        }
        if (typeof obj.score !== 'number' || !Array.isArray(obj.ingredients)) {
          reject(new EngineError('bad-output', 'Engine returned an unexpected JSON shape.'));
          return;
        }
        resolve(obj as Report);
      });
    });

    child.stdin.on('error', () => {
      /* process exited early; reported via 'close' / 'error' */
    });
    child.stdin.end(JSON.stringify(request), 'utf8');
  });
}
