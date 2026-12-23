// Locates ingredient text inside documents and maps engine offsets back to document offsets.
// Pure module (no `vscode` import) so it can be unit-tested with node:test.

export type InputSource =
  | 'selection'
  | 'ingredients-file'
  | 'json'
  | 'markdown'
  | 'plain-file'
  | 'quick-input'
  | 'barcode';

export interface ProductMeta {
  name?: string;
  category?: string;
  barcode?: string;
}

export interface ExtractedInput {
  text: string;
  source: InputSource;
  /** True when engine offsets can be mapped onto the document (diagnostics/hover). */
  mappable: boolean;
  /** UTF-16 document offset of text[0]. */
  baseOffset: number;
  /** For JSON string literals: offsetMap[i] = offset (relative to baseOffset) of decoded UTF-16 unit i. */
  offsetMap?: number[];
  product?: ProductMeta;
}

const JSON_TEXT_KEYS = ['ingredients_text_en', 'ingredients_text', 'ingredientsText', 'ingredients'];
const SIMPLE_ESCAPES: Record<string, string> = { '"': '"', '\\': '\\', '/': '/', b: '\b', f: '\f', n: '\n', r: '\r', t: '\t' };

export function extractFromDocument(fileName: string, languageId: string, content: string): ExtractedInput | undefined {
  const lower = fileName.toLowerCase();
  if (languageId === 'ingredients' || lower.endsWith('.ingredients')) {
    return content.trim() ? { text: content, source: 'ingredients-file', mappable: true, baseOffset: 0 } : undefined;
  }
  if (languageId === 'json' || languageId === 'jsonc' || lower.endsWith('.json')) {
    return extractFromJson(content);
  }
  if (languageId === 'markdown' || lower.endsWith('.md')) {
    return extractFromMarkdown(content);
  }
  return undefined;
}

interface DecodedString {
  value: string;
  map: number[];
}

/** Decode a JSON string literal whose body starts at `start` (just after the opening quote). */
export function decodeJsonString(content: string, start: number): DecodedString | undefined {
  const out: string[] = [];
  const map: number[] = [];
  let i = start;
  while (i < content.length) {
    const ch = content[i];
    if (ch === '"') {
      map.push(i - start);
      return { value: out.join(''), map };
    }
    if (ch === '\n') {
      return undefined;
    }
    if (ch === '\\') {
      const next = content[i + 1];
      if (next === 'u') {
        const hex = content.substr(i + 2, 4);
        if (!/^[0-9a-fA-F]{4}$/.test(hex)) {
          return undefined;
        }
        out.push(String.fromCharCode(parseInt(hex, 16)));
        map.push(i - start);
        i += 6;
        continue;
      }
      const simple = SIMPLE_ESCAPES[next];
      if (simple === undefined) {
        return undefined;
      }
      out.push(simple);
      map.push(i - start);
      i += 2;
      continue;
    }
    out.push(ch);
    map.push(i - start);
    i += 1;
  }
  return undefined;
}

function productMeta(content: string): ProductMeta | undefined {
  try {
    let obj = JSON.parse(content);
    if (obj && typeof obj === 'object' && obj.product && typeof obj.product === 'object') {
      obj = obj.product;
    }
    if (!obj || typeof obj !== 'object') {
      return undefined;
    }
    const cat = obj.categories_tags ?? obj.categories ?? obj.category;
    const category = Array.isArray(cat) ? cat[0] : typeof cat === 'string' ? cat : undefined;
    return {
      name: typeof (obj.product_name ?? obj.name) === 'string' ? obj.product_name ?? obj.name : undefined,
      category: typeof category === 'string' ? category : undefined,
      barcode: obj.code ?? obj.barcode ? String(obj.code ?? obj.barcode) : undefined,
    };
  } catch {
    return undefined;
  }
}

export function extractFromJson(content: string): ExtractedInput | undefined {
  const product = productMeta(content);
  for (const key of JSON_TEXT_KEYS) {
    const re = new RegExp(`"${key}"\\s*:\\s*"`, 'g');
    const m = re.exec(content);
    if (!m) {
      continue;
    }
    const bodyStart = m.index + m[0].length;
    const decoded = decodeJsonString(content, bodyStart);
    if (!decoded || !decoded.value.trim()) {
      continue;
    }
    const identity = decoded.map.every((v, i) => v === i);
    return {
      text: decoded.value,
      source: 'json',
      mappable: true,
      baseOffset: bodyStart,
      offsetMap: identity ? undefined : decoded.map,
      product,
    };
  }
  // `"ingredients": ["oats", "salt"]` — analyzable, but not position-mappable.
  try {
    let obj = JSON.parse(content);
    obj = obj?.product && typeof obj.product === 'object' ? obj.product : obj;
    if (Array.isArray(obj?.ingredients)) {
      const parts = obj.ingredients
        .map((v: unknown) => (typeof v === 'string' ? v : (v as { text?: unknown })?.text))
        .filter((v: unknown): v is string => typeof v === 'string' && v.trim().length > 0);
      if (parts.length) {
        return { text: parts.join(', '), source: 'json', mappable: false, baseOffset: 0, product };
      }
    }
  } catch {
    /* malformed JSON with no ingredient string: nothing to analyze */
  }
  return undefined;
}

const FENCE_RE = /```[ \t]*ingredients[ \t]*\r?\n([\s\S]*?)```/i;
const LINE_RE = /^[ \t]*[*_]{0,2}ingredients?[*_]{0,2}[ \t]*:[ \t]*[*_]{0,2}[ \t]*(\S.*)$/im;

export function extractFromMarkdown(content: string): ExtractedInput | undefined {
  for (const re of [FENCE_RE, LINE_RE]) {
    const m = re.exec(content);
    if (m && m[1].trim()) {
      const offsetInMatch = m[0].indexOf(m[1]);
      return {
        text: m[1].replace(/\s+$/, ''),
        source: 'markdown',
        mappable: true,
        baseOffset: m.index + offsetInMatch,
      };
    }
  }
  return undefined;
}

/** Python indexes strings by code point; JS by UTF-16 unit. Convert within `text`. */
export function codePointToUtf16(text: string, cpIndex: number): number {
  let units = 0;
  let cps = 0;
  while (cps < cpIndex && units < text.length) {
    const code = text.charCodeAt(units);
    units += code >= 0xd800 && code <= 0xdbff && units + 1 < text.length ? 2 : 1;
    cps += 1;
  }
  return units;
}

/** Map an engine (code-point) offset in `input.text` to an absolute UTF-16 document offset. */
export function toDocumentOffset(input: ExtractedInput, cpIndex: number): number {
  const unit = codePointToUtf16(input.text, cpIndex);
  if (input.offsetMap) {
    const clamped = Math.min(Math.max(unit, 0), input.offsetMap.length - 1);
    return input.baseOffset + input.offsetMap[clamped];
  }
  return input.baseOffset + unit;
}
