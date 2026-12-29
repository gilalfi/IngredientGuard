# dbt — IngredientGuard Gold tier

This project materialises the `dim_ingredient` + `ingredient_alias`
marts that the Postgres backend (`pipeline/ingredientguard/postgres_store.py`)
serves at analysis time. It is **not** required to run the engine —
the default dataset path (directory / JSON / SQLite) covers 100 % of
analyses. dbt exists for deployments that want a 100 k+ alias dataset
with pg_trgm fuzzy search backed by a GIN index.

Layout:

    dbt/
    ├── dbt_project.yml           profile / model-path config
    ├── profiles.yml.example      copy to ~/.dbt/profiles.yml
    └── models/
        ├── staging/              raw -> typed, dedupe, drop empties
        │   ├── stg_off_ingredients.sql
        │   └── stg_usda_foods.sql
        ├── intermediate/         merge OFF + USDA with precedence
        │   └── int_ingredients_merged.sql
        └── marts/                tables PostgresStore reads
            ├── dim_ingredient.sql
            ├── ingredient_alias.sql
            └── schema.yml        dbt tests + source declarations

The scheduled workflow (`.github/workflows/data-pipeline.yml`) runs:

    Bronze (raw OFF + USDA downloads, written as Parquet)
    -> Silver (pandera validation — pipeline/ingredientguard/pipelines/silver_schemas.py)
    -> Gold  (load into Postgres, then `dbt run && dbt test`)

Environments:

* `dev`  — local Postgres, meant for exploration. Password from
  `POSTGRES_PASSWORD` env var only — the profiles.yml.example never
  carries real credentials.
* `prod` — the production Postgres backing `PostgresStore`. Credentials
  come from GitHub Actions secrets in the workflow.

## Running locally

```bash
cd dbt
cp profiles.yml.example ~/.dbt/profiles.yml
# ...edit host/credentials, or export the env vars that profiles.yml.example references
dbt deps
dbt seed       # loads the curated seed as a dbt seed
dbt run
dbt test
```

## Boundary with the engine

* `pipeline/ingredientguard/` imports nothing from `dbt/`. The marts are
  consumed through `postgres_store.PostgresStore.load(dsn)` at runtime.
* `tools/import_graph_check.py` guards the one-way dependency.
