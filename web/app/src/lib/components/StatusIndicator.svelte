<script lang="ts">
  import { onDestroy, onMount } from 'svelte';
  import { t } from '$lib/i18n';
  import { probe, type ServiceStatus } from '$lib/api/status';

  export let pollMs = 60_000;

  let status: ServiceStatus = {
    state: 'unknown',
    updated_at: new Date(0).toISOString(),
    payload: null,
  };

  let timer: ReturnType<typeof setTimeout> | undefined;
  let controller: AbortController | undefined;
  let destroyed = false;

  async function tick() {
    if (destroyed) return;
    controller = new AbortController();
    const next = await probe(controller.signal);
    if (destroyed) return;
    status = next;
    // Back off faster when offline so we recover quickly on reconnect.
    const delay = next.state === 'offline' ? Math.min(10_000, pollMs) : pollMs;
    timer = setTimeout(tick, delay);
  }

  onMount(() => {
    void tick();
  });

  onDestroy(() => {
    destroyed = true;
    if (timer) clearTimeout(timer);
    controller?.abort();
  });

  $: label = {
    unknown: $t('status.unknown'),
    ok: $t('status.ok'),
    degraded: $t('status.degraded'),
    offline: $t('status.offline'),
  }[status.state];

  $: tooltip = status.payload
    ? `engine ${status.payload.engine_version} · dataset ${status.payload.dataset_version ?? '—'} · uptime ${status.payload.uptime_seconds}s`
    : status.detail ?? $t('status.checking');
</script>

<span
  class="status"
  data-testid="status-indicator"
  data-state={status.state}
  title={tooltip}
>
  <span class="dot" aria-hidden="true"></span>
  <span class="label">{label}</span>
</span>

<style>
  .status {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 12px;
    color: #475569;
  }
  .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #94a3b8;
    box-shadow: 0 0 0 2px #e2e8f0;
  }
  .status[data-state='ok'] .dot {
    background: #10b981;
    box-shadow: 0 0 0 2px #d1fae5;
  }
  .status[data-state='degraded'] .dot {
    background: #f59e0b;
    box-shadow: 0 0 0 2px #fef3c7;
  }
  .status[data-state='offline'] .dot {
    background: #ef4444;
    box-shadow: 0 0 0 2px #fee2e2;
  }
  .label {
    font-variant-numeric: tabular-nums;
  }
</style>
