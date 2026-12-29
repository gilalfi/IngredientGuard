"""Pandera schemas that gate the Silver tier of the data pipeline.

The scheduled `data-pipeline.yml` workflow runs:

    Bronze (raw OFF + USDA parquet)
        -> Silver (cleaned, typed, deduped parquet validated by these schemas)
        -> Gold   (Postgres via dbt, served through PostgresStore)

Pandera is imported lazily — this module raises a descriptive error on
first use when the optional dependency isn't installed. The `data-pipeline`
job installs it in the runner.
"""
from __future__ import annotations

from typing import Any, Callable

_PANDERA_HINT = (
    "Install `pandera[pandas]` to validate Silver-tier dataframes. "
    "Added only in the scheduled data-pipeline workflow; the engine "
    "never requires it at runtime."
)


def _pandera():
    try:
        import pandera.pandas as pa  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ImportError(_PANDERA_HINT) from exc
    return pa


def _build_off_ingredients() -> Any:
    pa = _pandera()
    return pa.DataFrameSchema(
        {
            # OFF canonical taxonomy id (e.g. 'en:sugar').
            "off_id": pa.Column(
                str, checks=pa.Check.str_matches(r"^[a-z]{2,3}:"), nullable=False, unique=True
            ),
            # Preferred English label.
            "name_en": pa.Column(str, nullable=False),
            "name_he": pa.Column(str, nullable=True),
            "parents": pa.Column(object, nullable=False),  # list[str]
            "synonyms": pa.Column(object, nullable=False),  # list[str]
            "wikidata": pa.Column(str, nullable=True),
            "nova_group": pa.Column(
                "Int64", checks=pa.Check.isin([1, 2, 3, 4]), nullable=True
            ),
            "flags": pa.Column(object, nullable=False),     # list[str]
        },
        strict=True,
        coerce=True,
    )


def _build_usda_foods() -> Any:
    pa = _pandera()
    return pa.DataFrameSchema(
        {
            "fdc_id": pa.Column("Int64", nullable=False, unique=True),
            "description": pa.Column(str, nullable=False),
            "data_type": pa.Column(
                str,
                checks=pa.Check.isin(["foundation_food", "sr_legacy_food"]),
                nullable=False,
            ),
            "food_category": pa.Column(str, nullable=True),
            "publication_date": pa.Column(str, nullable=True),
        },
        strict=True,
        coerce=True,
    )


def _build_merged() -> Any:
    pa = _pandera()
    return pa.DataFrameSchema(
        {
            "entry_id": pa.Column(
                str,
                checks=pa.Check.str_matches(r"^(ig:|E\d{3,4}|off:|usda:)"),
                nullable=False,
                unique=True,
            ),
            "type": pa.Column(str, checks=pa.Check.isin(["ingredient", "additive"]), nullable=False),
            "name": pa.Column(str, nullable=False),
            "category": pa.Column(str, nullable=True),
            "nova": pa.Column("Int64", checks=pa.Check.isin([1, 2, 3, 4]), nullable=True),
            "flags": pa.Column(object, nullable=False),
            "synonyms": pa.Column(object, nullable=False),
            "source": pa.Column(
                str,
                checks=pa.Check.isin(["curated", "off", "usda", "merged"]),
                nullable=False,
            ),
        },
        strict=True,
        coerce=True,
    )


# Lazy accessors — each call returns a fresh schema object so tests can
# monkeypatch without leaking state between modules.
SCHEMA_BUILDERS: dict[str, Callable[[], Any]] = {
    "off_ingredients": _build_off_ingredients,
    "usda_foods": _build_usda_foods,
    "merged": _build_merged,
}


def schema(name: str):
    try:
        return SCHEMA_BUILDERS[name]()
    except KeyError as exc:
        known = ", ".join(sorted(SCHEMA_BUILDERS))
        raise KeyError(f"unknown silver schema {name!r}; expected one of: {known}") from exc


def available() -> list[str]:
    return sorted(SCHEMA_BUILDERS)
