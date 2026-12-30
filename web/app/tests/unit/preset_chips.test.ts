import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/svelte';
import PresetChips, { PRESET_CHIPS } from '../../src/lib/components/PresetChips.svelte';
import { locale } from '../../src/lib/i18n';

describe('<PresetChips>', () => {
  it('ships five bilingual presets with distinct ids', () => {
    expect(PRESET_CHIPS).toHaveLength(5);
    const ids = PRESET_CHIPS.map((p) => p.id);
    expect(new Set(ids).size).toBe(5);
    for (const chip of PRESET_CHIPS) {
      expect(chip.text).toBeTruthy();
      expect(chip.label_en).toBeTruthy();
      expect(chip.label_he).toBeTruthy();
    }
  });

  it('every Hebrew label actually contains Hebrew characters', () => {
    const hebrewRange = /[֐-׿]/;
    for (const chip of PRESET_CHIPS) {
      expect(hebrewRange.test(chip.label_he), chip.id).toBe(true);
    }
  });

  it('renders one button per preset with English labels by default', () => {
    locale.set('en');
    const { container } = render(PresetChips);
    const buttons = container.querySelectorAll('[data-testid="preset-chip"]');
    expect(buttons).toHaveLength(5);
    expect(buttons[0].textContent).toBe(PRESET_CHIPS[0].label_en);
  });

  it('swaps labels when locale is Hebrew', () => {
    locale.set('he');
    const { container } = render(PresetChips);
    const buttons = container.querySelectorAll('[data-testid="preset-chip"]');
    expect(buttons[0].textContent).toBe(PRESET_CHIPS[0].label_he);
    locale.set('en');
  });

  it('emits `pick` with the chip payload on click', async () => {
    locale.set('en');
    const { component } = render(PresetChips);
    let picked: unknown = null;
    component.$on('pick', (ev) => {
      picked = (ev as CustomEvent).detail;
    });
    const buttons = screen.getAllByTestId('preset-chip');
    await fireEvent.click(buttons[2]);
    expect(picked).not.toBeNull();
    expect((picked as { id: string }).id).toBe(PRESET_CHIPS[2].id);
  });
});
