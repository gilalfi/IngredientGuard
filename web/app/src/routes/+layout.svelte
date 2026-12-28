<script lang="ts">
  import { onMount } from 'svelte';
  import { dir, locale, t } from '$lib/i18n';
  import LocaleSwitcher from '$lib/components/LocaleSwitcher.svelte';
  import StatusIndicator from '$lib/components/StatusIndicator.svelte';

  // `document` is unavailable during prerender (adapter-static builds HTML
  // at build time). onMount runs only on the client, and the `dir`/`locale`
  // stores push changes to `<html>` on every subsequent change.
  let unsubDir = () => {};
  let unsubLocale = () => {};
  onMount(() => {
    unsubDir = dir.subscribe((d) => {
      document.documentElement.dir = d;
    });
    unsubLocale = locale.subscribe((l) => {
      document.documentElement.lang = l;
    });
    return () => {
      unsubDir();
      unsubLocale();
    };
  });
</script>

<div class="app" data-testid="app-root">
  <header class="app-header">
    <div class="brand">
      <h1>{$t('app.title')}</h1>
      <nav class="app-nav" data-testid="app-nav">
        <a href="/">{$t('nav.home')}</a>
        <a href="/dashboard">{$t('nav.dashboard')}</a>
      </nav>
    </div>
    <div class="header-actions">
      <StatusIndicator />
      <LocaleSwitcher />
    </div>
  </header>

  <main class="app-main">
    <slot />
  </main>

  <footer class="app-footer">
    <small>{$t('app.tagline')}</small>
  </footer>
</div>

<style>
  :global(body) {
    margin: 0;
    font-family: system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif;
    color: #1a1a1a;
    background: #fafafa;
  }
  .app {
    max-width: 960px;
    margin: 0 auto;
    padding: 24px;
  }
  .app-header {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 16px;
    border-bottom: 1px solid #e5e5e5;
    padding-bottom: 12px;
    margin-bottom: 20px;
  }
  .app-header .brand {
    display: flex;
    align-items: baseline;
    gap: 20px;
  }
  .app-header h1 {
    margin: 0;
    font-size: 20px;
  }
  .app-nav {
    display: flex;
    gap: 12px;
  }
  .app-nav a {
    color: #475569;
    text-decoration: none;
    font-size: 13px;
    padding: 4px 8px;
    border-radius: 6px;
  }
  .app-nav a:hover {
    background: #e2e8f0;
    color: #0f172a;
  }
  .header-actions {
    display: flex;
    align-items: center;
    gap: 14px;
  }
  .app-footer {
    margin-top: 32px;
    color: #666;
    font-size: 12px;
  }
</style>
