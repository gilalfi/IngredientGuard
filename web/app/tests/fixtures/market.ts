import type {
  MarketCategorySummary,
  MarketManifest,
  MarketTopOffenders,
} from '../../src/lib/api/bi';

export const MARKET_MANIFEST: MarketManifest = {
  schema_version: 1,
  generated_at: '2026-12-28T00:00:00Z',
  source: 'off-israel.json',
  kind: 'market',
  category_count: 2,
  product_count: 120,
  dataset_version: 'sample-2026.12+abc',
  moh_thresholds_per_100g: { sugars_g: 22.5, salt_g: 1.5, saturated_fat_g: 5.0 },
};

export const MARKET_CATEGORY_SUMMARY: MarketCategorySummary = {
  schema_version: 1,
  generated_at: '2026-12-28T00:00:00Z',
  categories: [
    {
      category: 'sodas',
      product_count: 80,
      grade_counts: { A: 0, B: 2, C: 10, D: 25, E: 43 },
      nova_counts: { '1': 0, '2': 5, '3': 12, '4': 63 },
      with_added_sugar: 76,
      with_palm_oil: 1,
      red_sticker_free_nova_4: 24,
    },
    {
      category: 'snacks',
      product_count: 40,
      grade_counts: { A: 0, B: 1, C: 4, D: 15, E: 20 },
      nova_counts: { '1': 0, '2': 2, '3': 8, '4': 30 },
      with_added_sugar: 28,
      with_palm_oil: 18,
      red_sticker_free_nova_4: 9,
    },
  ],
  moh_thresholds: {
    sugars_100g: 22.5,
    salt_100g: 1.5,
    saturated_fat_100g: 5.0,
  },
};

export const MARKET_TOP_OFFENDERS: MarketTopOffenders = {
  schema_version: 1,
  generated_at: '2026-12-28T00:00:00Z',
  offenders: [
    {
      category: 'sodas',
      product_name: 'Soda X',
      barcode: null,
      score: 10,
      grade: 'E',
      nova: 4,
      flags: ['added_sugar', 'ultra_processed_marker'],
    },
    {
      category: 'snacks',
      product_name: 'Snack Y',
      barcode: null,
      score: 18,
      grade: 'E',
      nova: 4,
      flags: ['palm_oil', 'refined_oil'],
    },
  ],
};
