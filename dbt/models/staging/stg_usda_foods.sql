-- Silver -> Staging: typed USDA FoodData Central rows (foundation +
-- SR Legacy). Dropped rows with no `description` since there is nothing
-- to match against.

with source as (
    select *
    from {{ source('silver', 'usda_foods') }}
),

typed as (
    select
        fdc_id::int                             as fdc_id,
        trim(description)                       as description,
        trim(data_type)                         as data_type,
        nullif(trim(food_category), '')         as food_category,
        nullif(trim(publication_date), '')      as publication_date,
        current_timestamp                       as staged_at
    from source
)

select *
from typed
where description is not null
  and data_type in ('foundation_food', 'sr_legacy_food')
