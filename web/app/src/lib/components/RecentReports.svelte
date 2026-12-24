<script lang="ts">
  import { createEventDispatcher } from 'svelte';
  import { t } from '$lib/i18n';
  import type { HistoryRecord } from '$lib/history/db';

  export let records: HistoryRecord[] = [];
  export let max = 5;

  const dispatch = createEventDispatcher<{ open: HistoryRecord; clear: void }>();

  $: visible = records.slice(0, max);
</script>

{#if records.length > 0}
  <aside class="recent" data-testid="recent-reports">
    <header>
      <h3>{$t('recent.title')}</h3>
      <button
        type="button"
        class="link"
        on:click={() => dispatch('clear')}
        data-testid="recent-clear"
      >
        {$t('recent.clear')}
      </button>
    </header>
    <ol>
      {#each visible as record (record.fingerprint)}
        <li>
          <button
            type="button"
            class="row"
            data-grade={record.grade}
            data-testid="recent-row"
            on:click={() => dispatch('open', record)}
          >
            <span class="grade" aria-label={$t('report.grade')}>{record.grade}</span>
            <span class="score">{record.score}</span>
            <span class="text" title={record.input_text}>
              {record.input_text.slice(0, 48)}{record.input_text.length > 48 ? '…' : ''}
            </span>
            <time datetime={record.occurred_at}>{record.occurred_at.slice(0, 10)}</time>
          </button>
        </li>
      {/each}
    </ol>
    {#if records.length > max}
      <small class="more">+{records.length - max} {$t('recent.more')}</small>
    {/if}
  </aside>
{/if}

<style>
  .recent {
    border: 1px solid #e5e7eb;
    border-radius: 8px;
    padding: 10px 12px;
    background: #fff;
  }
  .recent header {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    margin-bottom: 6px;
  }
  .recent h3 {
    margin: 0;
    font-size: 13px;
  }
  .link {
    background: none;
    border: none;
    color: #1d4ed8;
    font: inherit;
    cursor: pointer;
    padding: 0;
    font-size: 12px;
  }
  ol {
    list-style: none;
    padding: 0;
    margin: 0;
    display: grid;
    gap: 4px;
  }
  .row {
    display: grid;
    grid-template-columns: 24px 36px 1fr auto;
    gap: 8px;
    align-items: center;
    width: 100%;
    background: none;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 4px 6px;
    cursor: pointer;
    font: inherit;
    text-align: start;
  }
  .row:hover {
    background: #f1f5f9;
    border-color: #e2e8f0;
  }
  .row[data-grade='A'] .grade { color: #065f46; }
  .row[data-grade='B'] .grade { color: #3f6212; }
  .row[data-grade='C'] .grade { color: #854d0e; }
  .row[data-grade='D'] .grade { color: #9a3412; }
  .row[data-grade='E'] .grade { color: #991b1b; }
  .grade { font-weight: 700; }
  .score { font-variant-numeric: tabular-nums; color: #334155; }
  .text { color: #475569; font-size: 12px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  time { color: #94a3b8; font-size: 11px; }
  .more { color: #64748b; font-size: 11px; display: block; margin-top: 6px; }
</style>
