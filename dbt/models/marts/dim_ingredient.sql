-- Mart: `dim_ingredient` — the canonical row served by `PostgresStore`.
-- See `pipeline/ingredientguard/postgres_store.py` for the Python-side
-- contract and SQL expectations.

{{ config(
    materialized='table',
    indexes=[
        {'columns': ['entry_id'], 'unique': true},
        {'columns': ['type']}
    ]
) }}

with merged as (
    select * from {{ ref('int_ingredients_merged') }}
),

-- Attach additive risk + function from the curated seed. The curated
-- seed ships the E-number taxonomy with risk tiers; OFF / USDA don't.
curated_additives as (
    select
        entry_id,
        risk,
        function
    from {{ source('curated', 'additives_seed') }}
)

select
    m.entry_id,
    m.type,
    m.name,
    m.category,
    m.nova,
    m.flags,
    m.synonyms,
    a.risk,
    a.function,
    m.source
from merged m
left join curated_additives a using (entry_id)
