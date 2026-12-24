<script lang="ts">
  import { locale, setLocale, SUPPORTED_LOCALES, t, type Locale } from '$lib/i18n';

  function onChange(event: Event) {
    const target = event.currentTarget as HTMLSelectElement;
    setLocale(target.value as Locale);
  }
</script>

<label class="locale-switcher">
  <span class="visually-hidden">{$t('locale.switch_label')}</span>
  <select aria-label={$t('locale.switch_label')} value={$locale} on:change={onChange} data-testid="locale-select">
    {#each SUPPORTED_LOCALES as code}
      <option value={code}>{$t('locale.' + code)}</option>
    {/each}
  </select>
</label>

<style>
  .locale-switcher select {
    font: inherit;
    padding: 4px 8px;
    border: 1px solid #d0d0d0;
    border-radius: 6px;
    background: #fff;
    color: inherit;
  }
  .visually-hidden {
    position: absolute;
    width: 1px;
    height: 1px;
    padding: 0;
    margin: -1px;
    overflow: hidden;
    clip: rect(0, 0, 0, 0);
    white-space: nowrap;
    border: 0;
  }
</style>
