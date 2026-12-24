// Tiny domain → range helpers shared by the inline-SVG chart components.
//
// No external chart library ships with this repo — both the Python-side
// `tools/bi_dashboard.py` and the TS-side components here hand-roll the
// same primitives so the two surfaces stay comparable without a runtime
// dependency.

export interface LinearScale {
  domain: readonly [number, number];
  range: readonly [number, number];
  /** Map a domain value to range (clamped to the range on overflow). */
  (value: number): number;
}

/** Clamp a number to the inclusive range `[min, max]`. */
export function clamp(value: number, min: number, max: number): number {
  if (value < min) return min;
  if (value > max) return max;
  return value;
}

export function linearScale(
  domain: readonly [number, number],
  range: readonly [number, number],
): LinearScale {
  const [d0, d1] = domain;
  const [r0, r1] = range;
  const span = d1 - d0;
  const fn = (value: number) => {
    if (span === 0) {
      return (r0 + r1) / 2;
    }
    const t = (value - d0) / span;
    return clamp(r0 + t * (r1 - r0), Math.min(r0, r1), Math.max(r0, r1));
  };
  return Object.assign(fn, { domain, range });
}

/** Return `[min, max]` across a sequence of numbers, with a 0 floor if all
 *  values are non-negative (so bars visually start at zero rather than at
 *  the smallest observed value). */
export function autoDomain(values: Iterable<number>): [number, number] {
  let min = Number.POSITIVE_INFINITY;
  let max = Number.NEGATIVE_INFINITY;
  let any = false;
  for (const v of values) {
    if (!Number.isFinite(v)) continue;
    any = true;
    if (v < min) min = v;
    if (v > max) max = v;
  }
  if (!any) return [0, 1];
  if (min === max) return [min - 1, max + 1];
  if (min > 0) min = 0;
  return [min, max];
}

/** Format a number for axis labels with a small, predictable precision. */
export function formatNumber(value: number): string {
  if (!Number.isFinite(value)) return '—';
  const abs = Math.abs(value);
  if (abs >= 1000) return value.toFixed(0);
  if (abs >= 10) return value.toFixed(1);
  return value.toFixed(2);
}
