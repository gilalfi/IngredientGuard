<script lang="ts">
  import { t } from '$lib/i18n';
</script>

<section class="intro" data-testid="home-intro">
  <p>{$t('home.coming_soon')}</p>
  <form class="placeholder" onsubmit={(e) => e.preventDefault()}>
    <label class="field">
      <span>{$t('home.placeholder_label')}</span>
      <textarea rows="4" placeholder={$t('home.placeholder_example')} disabled></textarea>
    </label>
  </form>
</section>

<style>
  .intro {
    display: grid;
    gap: 16px;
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
    opacity: 0.7;
  }
</style>
