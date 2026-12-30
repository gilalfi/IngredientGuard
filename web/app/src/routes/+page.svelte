<script lang="ts">
  import { onMount } from 'svelte';
  import { t } from '$lib/i18n';
  import { analyze, type AnalyzeResult } from '$lib/api/analyze';
  import type { Report } from '$lib/api/types';
  import ReportView from '$lib/components/Report.svelte';
  import RecentReports from '$lib/components/RecentReports.svelte';
  import PresetChips, { type PresetChip } from '$lib/components/PresetChips.svelte';
  import ProfileControls, {
    DEFAULT_PROFILE,
    type ProfileValue,
  } from '$lib/components/ProfileControls.svelte';
  import {
    clearAll as clearHistory,
    isSupported as historySupported,
    listRecords,
    putRecord,
    toRecord,
    type HistoryRecord,
  } from '$lib/history/db';

  let text = '';
  let inflight = false;
  let error: string | null = null;
  let report: Report | null = null;
  let recent: HistoryRecord[] = [];
  let profile: ProfileValue = { ...DEFAULT_PROFILE };

  onMount(async () => {
    if (historySupported()) {
      recent = await listRecords();
    }
  });

  async function refreshRecent() {
    if (historySupported()) {
      recent = await listRecords();
    }
  }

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
        // Always 'auto' so a Hebrew label pasted while the UI is in
        // English still gets the Hebrew locale table loaded.
        locale: 'auto',
        profile: {
          strictness: profile.strictness,
          flagAddedSugars: profile.flagAddedSugars,
          dairyFreeFocus: profile.dairyFreeFocus,
        },
      });
      if (result.ok) {
        report = result.report;
        try {
          await putRecord(toRecord(result.report));
          await refreshRecent();
        } catch {
          // History failures must never block the analyze flow.
        }
      } else {
        error = result.detail;
      }
    } finally {
      inflight = false;
    }
  }

  function clearForm() {
    text = '';
    report = null;
    error = null;
  }

  async function onClearHistory() {
    await clearHistory();
    await refreshRecent();
  }

  function openRecord(event: CustomEvent<HistoryRecord>) {
    report = event.detail.report;
    text = event.detail.input_text;
    error = null;
  }

  function onPresetPick(event: CustomEvent<PresetChip>) {
    text = event.detail.text;
    error = null;
  }

  function onProfileChange(event: CustomEvent<ProfileValue>) {
    profile = event.detail;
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

    <PresetChips on:pick={onPresetPick} />

    <ProfileControls value={profile} disabled={inflight} on:change={onProfileChange} />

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
        on:click={clearForm}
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

  <RecentReports
    records={recent}
    on:open={openRecord}
    on:clear={onClearHistory}
  />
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
