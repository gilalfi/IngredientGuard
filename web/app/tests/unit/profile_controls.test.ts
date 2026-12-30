import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/svelte';
import ProfileControls, {
  DEFAULT_PROFILE,
  STRICTNESS_VALUES,
} from '../../src/lib/components/ProfileControls.svelte';

describe('<ProfileControls>', () => {
  it('ships a balanced-flag-defaults default + three strictness levels', () => {
    expect(DEFAULT_PROFILE).toEqual({
      strictness: 'balanced',
      flagAddedSugars: true,
      dairyFreeFocus: false,
    });
    expect([...STRICTNESS_VALUES]).toEqual(['relaxed', 'balanced', 'strict']);
  });

  it('renders with defaults when no value prop is passed', () => {
    render(ProfileControls);
    const select = screen.getByTestId('profile-strictness') as HTMLSelectElement;
    expect(select.value).toBe('balanced');
    const sugars = screen.getByTestId('profile-flag-added-sugars') as HTMLInputElement;
    const dairy = screen.getByTestId('profile-dairy-free') as HTMLInputElement;
    expect(sugars.checked).toBe(true);
    expect(dairy.checked).toBe(false);
  });

  it('dispatches `change` with the next value on strictness change', async () => {
    const { component } = render(ProfileControls);
    const emitted: unknown[] = [];
    component.$on('change', (ev) => emitted.push((ev as CustomEvent).detail));
    const select = screen.getByTestId('profile-strictness') as HTMLSelectElement;
    await fireEvent.change(select, { target: { value: 'strict' } });
    expect(emitted).toHaveLength(1);
    expect((emitted[0] as { strictness: string }).strictness).toBe('strict');
  });

  it('dispatches on toggle of added-sugars + dairy-free', async () => {
    const { component } = render(ProfileControls);
    const emitted: unknown[] = [];
    component.$on('change', (ev) => emitted.push((ev as CustomEvent).detail));
    const sugars = screen.getByTestId('profile-flag-added-sugars') as HTMLInputElement;
    const dairy = screen.getByTestId('profile-dairy-free') as HTMLInputElement;
    await fireEvent.click(sugars); // flip off
    await fireEvent.click(dairy);  // flip on
    expect(emitted).toHaveLength(2);
    expect((emitted[0] as { flagAddedSugars: boolean }).flagAddedSugars).toBe(false);
    expect((emitted[1] as { dairyFreeFocus: boolean }).dairyFreeFocus).toBe(true);
  });

  it('accepts a provided value and reflects it in the controls', () => {
    render(ProfileControls, {
      props: {
        value: { strictness: 'strict', flagAddedSugars: false, dairyFreeFocus: true },
      },
    });
    expect((screen.getByTestId('profile-strictness') as HTMLSelectElement).value).toBe('strict');
    expect((screen.getByTestId('profile-flag-added-sugars') as HTMLInputElement).checked).toBe(false);
    expect((screen.getByTestId('profile-dairy-free') as HTMLInputElement).checked).toBe(true);
  });

  it('disables the whole group when `disabled` prop is true', () => {
    const { container } = render(ProfileControls, { props: { disabled: true } });
    const fieldset = container.querySelector('[data-testid="profile-controls"]') as HTMLFieldSetElement;
    expect(fieldset.disabled).toBe(true);
  });
});
