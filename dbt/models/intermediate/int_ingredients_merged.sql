-- Intermediate: merge OFF + USDA into a single `(entry_id, type, name,
-- category, nova, flags, synonyms, source)` shape the marts will serve.
--
-- Precedence: curated seed rows (loaded as `source = 'curated'`) win
-- over OFF; OFF wins over USDA. The precedence lives in the ranking
-- CTE below so it is reviewable in one place.

with curated as (
    select
        'ig:' || off_id         as entry_id,
        'ingredient'            as type,
        name_en                 as name,
        split_part(off_id, ':', 2) as category,
        nova_group              as nova,
        flags,
        synonyms,
        'curated'               as source
    from {{ ref('stg_off_ingredients') }}
    where wikidata is not null   -- treat Wikidata-anchored rows as curated
),

off as (
    select
        'off:' || off_id        as entry_id,
        'ingredient'            as type,
        name_en                 as name,
        split_part(off_id, ':', 2) as category,
        nova_group              as nova,
        flags,
        synonyms,
        'off'                   as source
    from {{ ref('stg_off_ingredients') }}
    where wikidata is null
),

usda as (
    select
        'usda:' || fdc_id::text as entry_id,
        'ingredient'            as type,
        description             as name,
        food_category           as category,
        null::int               as nova,
        '[]'::jsonb             as flags,
        '[]'::jsonb             as synonyms,
        'usda'                  as source
    from {{ ref('stg_usda_foods') }}
),

unioned as (
    select 1 as precedence, * from curated
    union all
    select 2 as precedence, * from off
    union all
    select 3 as precedence, * from usda
),

ranked as (
    select
        *,
        row_number() over (
            partition by lower(name)
            order by precedence, entry_id
        ) as rn
    from unioned
)

select
    entry_id, type, name, category, nova, flags, synonyms, source
from ranked
where rn = 1
