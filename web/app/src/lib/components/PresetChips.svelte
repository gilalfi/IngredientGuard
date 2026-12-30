<script lang="ts" context="module">
  // Five bilingual presets. Each entry's `text` is the raw ingredient
  // string the chip puts in the textarea. Labels are displayed per
  // active locale. Edit this list to tune the "poster-child" examples
  // on the home page.
  export interface PresetChip {
    id: string;
    text: string;
    label_en: string;
    label_he: string;
  }

  export const PRESET_CHIPS: PresetChip[] = [
    {
      id: 'whole-wheat-crackers',
      text: 'רכיבים: קמח חיטה מלא, מים, שמן זית, מלח ים',
      label_en: 'Whole-wheat crackers (HE)',
      label_he: 'קרקרים מחיטה מלאה',
    },
    {
      id: 'hazelnut-cocoa-spread',
      text: 'Ingredients: sugar, palm oil, hazelnuts (13%), skimmed milk powder, fat-reduced cocoa (7.4%), emulsifier: lecithins (soya), vanillin',
      label_en: 'Hazelnut cocoa spread',
      label_he: 'ממרח קקאו ואגוזי לוז',
    },
    {
      id: 'diet-cola',
      text: 'Ingredients: carbonated water, caramel colour, acidifier: phosphoric acid, sweeteners (aspartame, acesulfame K), natural flavourings including caffeine',
      label_en: 'Diet cola',
      label_he: 'קולה דיאט',
    },
    {
      id: 'chewy-granola-bar',
      text: 'Ingredients: whole grain oats, honey, cane sugar, sunflower oil, dates, puffed rice, sorbitol, salt',
      label_en: 'Chewy granola bar',
      label_he: 'חטיף גרנולה רך',
    },
    {
      id: 'choco-cookies',
      text: 'Ingredients: wheat flour, sugar, palm oil, cocoa powder, glucose-fructose syrup, salt, raising agents (sodium bicarbonate), emulsifier (soy lecithin), natural vanilla flavour',
      label_en: 'Chocolate sandwich cookies',
      label_he: 'עוגיות סנדוויץ׳ שוקולד',
    },
  ];
</script>

<script lang="ts">
  import { createEventDispatcher } from 'svelte';
  import { locale, t } from '$lib/i18n';

  const dispatch = createEventDispatcher<{ pick: PresetChip }>();

  function pick(chip: PresetChip) {
    dispatch('pick', chip);
  }

  $: labelOf = (chip: PresetChip) => ($locale === 'he' ? chip.label_he : chip.label_en);
</script>

<div class="chips" data-testid="preset-chips" role="group" aria-label={$t('presets.label')}>
  <span class="legend">{$t('presets.label')}</span>
  {#each PRESET_CHIPS as chip (chip.id)}
    <button
      type="button"
      class="chip"
      data-testid="preset-chip"
      data-chip-id={chip.id}
      on:click={() => pick(chip)}
    >
      {labelOf(chip)}
    </button>
  {/each}
</div>

<style>
  .chips {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
  }
  .legend {
    font-size: 12px;
    color: #64748b;
    margin-inline-end: 4px;
  }
  .chip {
    font: inherit;
    font-size: 12px;
    padding: 4px 10px;
    border: 1px solid #cbd5e1;
    border-radius: 999px;
    background: #f8fafc;
    color: #0f172a;
    cursor: pointer;
  }
  .chip:hover {
    background: #e2e8f0;
    border-color: #94a3b8;
  }
</style>
