<script lang="ts">
  import { locale, t } from '$lib/i18n';
  import { analyze, type AnalyzeResult } from '$lib/api/analyze';
  import type { Report } from '$lib/api/types';
  import ReportView from '$lib/components/Report.svelte';

  let text = '';
  let inflight = false;
  let error: string | null = null;
  let report: Report | null = null;

  async function onSubmit(event: Event) {
    event.preventDefault();
    if (!text.trim() || inflight) {
      return;
    }
    inflight = true;
    error = null;
    report = null;
    try {
      const result: AnalyzeResult = await analyze({
        text,
        locale: $locale === 'he' ? 'auto' : 'en',
      });
      if (result.ok) {
        report = result.report;
      } else {
        error = result.detail;
      }
    } finally {
      inflight = false;
    }
  }

  function clearAll() {
    text = '';
    report = null;
    error = null;
  }
</script>

<section class="intro" data-testid="home-intro">
  <form class="analyze-form" on:submit={onSubmit} data-testid="analyze-form">
    <label class="field">
      <span>{$t('home.placeholder_label')}</span>
      <textarea
        rows="4"
        placeholder={$t('home.placeholder_example')}
        bind:value={text}
        disabled={inflight}
        data-testid="analyze-input"
      ></textarea>
    </label>
    <div class="actions">
      <button
        type="submit"
        disabled={inflight || !text.trim()}
        data-testid="analyze-submit"
      >
        {inflight ? $t('home.analyzing') : $t('home.analyze')}
      </button>
      <button
        type="button"
        class="secondary"
        on:click={clearAll}
        disabled={inflight || (!text && !report && !error)}
        data-testid="analyze-clear"
      >
        {$t('home.clear')}
      </button>
    </div>
  </form>

  {#if error}
    <div class="error" role="alert" data-testid="analyze-error">
      <strong>{$t('home.error_prefix')}:</strong> {error}
    </div>
  {/if}

  {#if report}
    <ReportView {report} />
  {/if}
</section>

<style>
  .intro {
    display: grid;
    gap: 16px;
  }
  .analyze-form {
    display: grid;
    gap: 12px;
  }
  .field {
    display: grid;
    gap: 6px;
  }
  .field span {
    font-weight: 600;
    font-size: 13px;
  }
  textarea {
    font: inherit;
    padding: 8px;
    border: 1px solid #d0d0d0;
    border-radius: 6px;
    resize: vertical;
    background: #fff;
  }
  textarea:disabled {
    opacity: 0.6;
  }
  .actions {
    display: flex;
    gap: 8px;
  }
  button {
    font: inherit;
    padding: 8px 14px;
    border-radius: 6px;
    border: 1px solid #1d4ed8;
    background: #2463eb;
    color: #fff;
    cursor: pointer;
  }
  button:disabled {
    cursor: not-allowed;
    opacity: 0.6;
  }
  button.secondary {
    background: #fff;
    color: #0f172a;
    border-color: #cbd5e1;
  }
  .error {
    background: #fee2e2;
    border: 1px solid #fca5a5;
    color: #7f1d1d;
    padding: 10px 12px;
    border-radius: 6px;
    font-size: 13px;
  }
</style>
