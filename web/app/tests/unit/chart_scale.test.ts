import { describe, expect, it } from 'vitest';
import { autoDomain, clamp, formatNumber, linearScale } from '../../src/lib/charts/scale';

describe('clamp', () => {
  it('returns bounds when value is outside the range', () => {
    expect(clamp(-5, 0, 10)).toBe(0);
    expect(clamp(15, 0, 10)).toBe(10);
  });
  it('passes through in-range values', () => {
    expect(clamp(3, 0, 10)).toBe(3);
  });
});

describe('linearScale', () => {
  it('maps domain endpoints to range endpoints', () => {
    const s = linearScale([0, 10], [0, 100]);
    expect(s(0)).toBe(0);
    expect(s(10)).toBe(100);
    expect(s(5)).toBe(50);
  });

  it('clamps values outside the domain into the range', () => {
    const s = linearScale([0, 10], [0, 100]);
    expect(s(-5)).toBe(0);
    expect(s(20)).toBe(100);
  });

  it('inverts cleanly when the range is descending', () => {
    // Useful for SVG y-axes where y grows downward but higher values should
    // sit near the top.
    const s = linearScale([0, 1], [100, 0]);
    expect(s(0)).toBe(100);
    expect(s(1)).toBe(0);
    expect(s(0.5)).toBeCloseTo(50, 5);
  });

  it('returns the midpoint when the domain is a single value', () => {
    const s = linearScale([5, 5], [0, 10]);
    expect(s(5)).toBe(5);
  });
});

describe('autoDomain', () => {
  it('pins the floor to 0 when every value is non-negative', () => {
    expect(autoDomain([2, 5, 8])).toEqual([0, 8]);
  });

  it('keeps negatives in the domain for signed data', () => {
    expect(autoDomain([-25, -5, 3])).toEqual([-25, 3]);
  });

  it('falls back to [0, 1] when the input is empty', () => {
    expect(autoDomain([])).toEqual([0, 1]);
  });

  it('pads a flat series so the scale is not zero-span', () => {
    expect(autoDomain([7, 7, 7])).toEqual([6, 8]);
  });

  it('ignores non-finite values', () => {
    expect(autoDomain([1, NaN, Infinity, 2])).toEqual([0, 2]);
  });
});

describe('formatNumber', () => {
  it('abbreviates with 2 decimals under 10', () => {
    expect(formatNumber(0.3333)).toBe('0.33');
  });
  it('uses 1 decimal between 10 and 1000', () => {
    expect(formatNumber(42.5)).toBe('42.5');
  });
  it('drops decimals at thousands', () => {
    expect(formatNumber(2500)).toBe('2500');
  });
  it('renders em-dash on non-finite', () => {
    expect(formatNumber(NaN)).toBe('—');
    expect(formatNumber(Infinity)).toBe('—');
  });
});
