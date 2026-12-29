-- Silver -> Staging: typed, deduped Open Food Facts taxonomy rows.
-- The source table is loaded by `tools/ingest_off.py` from the Silver
-- parquet produced by the data-pipeline workflow.
--
-- No business logic here: only renames, type casts, and dropping rows
-- without a usable English label. Business rules live in `intermediate/`.

with source as (
    select *
    from {{ source('silver', 'off_ingredients') }}
),

typed as (
    select
        trim(off_id)                                              as off_id,
        nullif(trim(name_en), '')                                 as name_en,
        nullif(trim(name_he), '')                                 as name_he,
        coalesce(parents,  '[]'::jsonb)                           as parents,
        coalesce(synonyms, '[]'::jsonb)                           as synonyms,
        nullif(trim(wikidata), '')                                as wikidata,
        nova_group::int                                           as nova_group,
        coalesce(flags,    '[]'::jsonb)                           as flags,
        current_timestamp                                         as staged_at
    from source
)

select *
from typed
where name_en is not null
