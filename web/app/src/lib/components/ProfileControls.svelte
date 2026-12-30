<script lang="ts" context="module">
  // Subset of `HealthProfile` the UI exposes. Mirrors the shape the
  // Python engine accepts via `HealthProfile.from_dict`.
  export type Strictness = 'relaxed' | 'balanced' | 'strict';

  export interface ProfileValue {
    strictness: Strictness;
    flagAddedSugars: boolean;
    dairyFreeFocus: boolean;
  }

  export const DEFAULT_PROFILE: ProfileValue = {
    strictness: 'balanced',
    flagAddedSugars: true,
    dairyFreeFocus: false,
  };

  export const STRICTNESS_VALUES: readonly Strictness[] = ['relaxed', 'balanced', 'strict'] as const;
</script>

<script lang="ts">
  import { createEventDispatcher } from 'svelte';
  import { t } from '$lib/i18n';

  export let value: ProfileValue = { ...DEFAULT_PROFILE };
  export let disabled = false;

  const dispatch = createEventDispatcher<{ change: ProfileValue }>();

  function emit() {
    dispatch('change', { ...value });
  }

  function onStrictnessChange(event: Event) {
    const target = event.currentTarget as HTMLSelectElement;
    value = { ...value, strictness: target.value as Strictness };
    emit();
  }

  function onSugarsToggle(event: Event) {
    const target = event.currentTarget as HTMLInputElement;
    value = { ...value, flagAddedSugars: target.checked };
    emit();
  }

  function onDairyToggle(event: Event) {
    const target = event.currentTarget as HTMLInputElement;
    value = { ...value, dairyFreeFocus: target.checked };
    emit();
  }
</script>

<fieldset class="profile" data-testid="profile-controls" {disabled}>
  <legend>{$t('profile.legend')}</legend>

  <label class="strictness">
    <span>{$t('profile.strictness')}</span>
    <select
      value={value.strictness}
      on:change={onStrictnessChange}
      data-testid="profile-strictness"
    >
      {#each STRICTNESS_VALUES as option}
        <option value={option}>{$t(`profile.strictness.${option}`)}</option>
      {/each}
    </select>
  </label>

  <label class="toggle">
    <input
      type="checkbox"
      checked={value.flagAddedSugars}
      on:change={onSugarsToggle}
      data-testid="profile-flag-added-sugars"
    />
    <span>{$t('profile.flag_added_sugars')}</span>
  </label>

  <label class="toggle">
    <input
      type="checkbox"
      checked={value.dairyFreeFocus}
      on:change={onDairyToggle}
      data-testid="profile-dairy-free"
    />
    <span>{$t('profile.dairy_free_focus')}</span>
  </label>
</fieldset>

<style>
  .profile {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 14px;
    border: 1px solid #e5e7eb;
    border-radius: 8px;
    padding: 8px 12px;
    background: #fff;
    font-size: 12px;
  }
  legend {
    padding: 0 6px;
    color: #475569;
    font-weight: 600;
  }
  .strictness {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .strictness select {
    font: inherit;
    padding: 2px 6px;
    border: 1px solid #cbd5e1;
    border-radius: 6px;
    background: #fff;
  }
  .toggle {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    cursor: pointer;
  }
  .toggle input {
    accent-color: #2463eb;
  }
  .profile:disabled,
  .profile[disabled] {
    opacity: 0.6;
    pointer-events: none;
  }
</style>
