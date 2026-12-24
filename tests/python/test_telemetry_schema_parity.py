"""Telemetry schema parity.

The canonical schema lives in `CATALOG` (dict) in two places:
  * `pipeline/ingredientguard/telemetry/events.py`
  * `extension/src/telemetry/events.ts`

Both must agree, and each side's dataclass / interface must match its CATALOG.
These tests catch drift:
  1. Python CATALOG parses the TS CATALOG (lifted out of the .ts file as JSON)
     and both must be byte-for-byte equal.
  2. Every CATALOG entry has a corresponding Python dataclass whose field
     names and optional-ness match CATALOG exactly.
  3. Dataclass declarations in events.py cover every catalog_key.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from ingredientguard.telemetry import events

EXTENSION_EVENTS_TS = (
    Path(__file__).resolve().parents[2] / "extension" / "src" / "telemetry" / "events.ts"
)


def _extract_ts_catalog(text: str) -> dict:
    """Pull the inner object of `export const CATALOG = { ... } as const;` and
    parse it as JSON. Requires the inner object to be strict-JSON-parseable
    (double quotes, no trailing commas, no comments)."""
    match = re.search(
        r"export const CATALOG\s*=\s*(\{.*?\})\s*as const;",
        text,
        flags=re.DOTALL,
    )
    assert match, "could not locate `export const CATALOG = {...} as const;` in events.ts"
    return json.loads(match.group(1))


@pytest.fixture(scope="module")
def ts_catalog() -> dict:
    assert EXTENSION_EVENTS_TS.exists(), f"missing {EXTENSION_EVENTS_TS}"
    return _extract_ts_catalog(EXTENSION_EVENTS_TS.read_text(encoding="utf-8"))


def test_python_and_ts_catalogs_agree(ts_catalog: dict) -> None:
    assert ts_catalog == events.CATALOG


def test_top_level_events_match_catalog_keys(ts_catalog: dict) -> None:
    # TS exports a readonly tuple of top-level event names; confirm both sides
    # list the same set of events (ignoring nested-row entries).
    text = EXTENSION_EVENTS_TS.read_text(encoding="utf-8")
    match = re.search(
        r"export const TOP_LEVEL_EVENTS\s*=\s*\[(.*?)\]\s*as const;",
        text,
        flags=re.DOTALL,
    )
    assert match, "could not locate TOP_LEVEL_EVENTS array in events.ts"
    ts_top = tuple(re.findall(r'"([^"]+)"', match.group(1)))
    assert ts_top == events.TOP_LEVEL_EVENTS
    for name in events.TOP_LEVEL_EVENTS:
        assert name in events.CATALOG, f"top-level event {name!r} missing from CATALOG"


def test_every_catalog_key_has_a_dataclass() -> None:
    missing = sorted(set(events.CATALOG) - set(events.DATACLASS_BY_CATALOG_KEY))
    extra = sorted(set(events.DATACLASS_BY_CATALOG_KEY) - set(events.CATALOG))
    assert not missing, f"CATALOG keys without a dataclass: {missing}"
    assert not extra, f"dataclasses with no CATALOG entry: {extra}"


@pytest.mark.parametrize("catalog_key", sorted(events.CATALOG.keys()))
def test_dataclass_fields_match_catalog(catalog_key: str) -> None:
    spec = events.CATALOG[catalog_key]
    cls = events.DATACLASS_BY_CATALOG_KEY[catalog_key]

    expected_fields = set(spec.keys())
    actual_fields = set(events.dataclass_field_names(cls))
    assert actual_fields == expected_fields, (
        f"{cls.__name__}: field name drift. "
        f"only in catalog: {sorted(expected_fields - actual_fields)}; "
        f"only in dataclass: {sorted(actual_fields - expected_fields)}"
    )

    for field_name, field_spec in spec.items():
        expected_optional = bool(field_spec["optional"])
        actual_optional = events.dataclass_field_is_optional(cls, field_name)
        assert actual_optional == expected_optional, (
            f"{cls.__name__}.{field_name}: optional drift "
            f"(catalog={expected_optional}, dataclass={actual_optional})"
        )


def test_nested_type_references_resolve() -> None:
    """Any `array:<name>` or `object:<name>` in CATALOG must point at a key
    that also exists in CATALOG — protects against typos."""
    for catalog_key, spec in events.CATALOG.items():
        for field_name, field_spec in spec.items():
            t = field_spec["type"]
            if t.startswith("array:") or t.startswith("object:"):
                referenced = t.split(":", 1)[1]
                if referenced == "string":
                    continue
                assert referenced in events.CATALOG, (
                    f"{catalog_key}.{field_name} references unknown type {t!r}"
                )
