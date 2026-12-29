-- Mart: `ingredient_alias` — exploded (alias, entry_id, is_primary)
-- rows. One row per (entry_id, canonical_name) marked is_primary=true,
-- plus one row per synonym marked is_primary=false. Backed by a
-- pg_trgm GIN index on `alias` so PostgresStore's fuzzy fallback hits
-- the index instead of a seq scan.

{{ config(
    materialized='table',
    post_hook=[
        "CREATE EXTENSION IF NOT EXISTS pg_trgm",
        "CREATE INDEX IF NOT EXISTS ingredient_alias_trgm_idx ON {{ this }} USING GIN (alias gin_trgm_ops)"
    ],
    indexes=[
        {'columns': ['alias'], 'unique': true},
        {'columns': ['entry_id']}
    ]
) }}

with primaries as (
    select
        lower(trim(name)) as alias,
        entry_id,
        true              as is_primary
    from {{ ref('dim_ingredient') }}
    where name is not null
),

synonym_rows as (
    select
        lower(trim(syn))  as alias,
        entry_id,
        false             as is_primary
    from {{ ref('dim_ingredient') }},
         jsonb_array_elements_text(synonyms) as syn
    where syn is not null
      and trim(syn) <> ''
),

combined as (
    select * from primaries
    union all
    select * from synonym_rows
),

-- Deduplicate aliases, preferring primary rows on collision.
deduped as (
    select
        alias,
        entry_id,
        bool_or(is_primary) as is_primary,
        row_number() over (
            partition by alias
            order by case when is_primary then 0 else 1 end, entry_id
        ) as rn
    from combined
    group by alias, entry_id, is_primary
)

select alias, entry_id, is_primary
from deduped
where rn = 1
