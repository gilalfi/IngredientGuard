"""Telemetry event schema — the contract shared by the Python engine and the
TypeScript extension.

`CATALOG` is the canonical source of truth. Both the Python dataclasses in this
module and the TypeScript interfaces in `extension/src/telemetry/events.ts`
mirror it. Drift is caught by `tests/python/test_telemetry_schema_parity.py`.

Type vocabulary used in CATALOG:
  string                 -> TEXT
  integer                -> INTEGER
  number                 -> REAL
  boolean                -> INTEGER 0/1 at the storage layer
  object:<catalog_key>   -> nested object defined elsewhere in CATALOG
  array:string           -> JSON array of strings (stored as JSON TEXT)
  array:<catalog_key>    -> JSON array of nested objects
"""
from __future__ import annotations

from dataclasses import dataclass, fields
from typing import Any, Mapping, Optional, Union, get_args, get_origin

# ---------------------------------------------------------------------------
# Canonical schema
# ---------------------------------------------------------------------------

# Field spec: {"type": str, "optional": bool}
FieldSpec = Mapping[str, Any]

CATALOG: dict[str, dict[str, FieldSpec]] = {
    # ---------- top-level events ----------
    "session_start": {
        "session_id":        {"type": "string",  "optional": False},
        "occurred_at":       {"type": "string",  "optional": False},
        "extension_version": {"type": "string",  "optional": False},
        "engine_version":    {"type": "string",  "optional": False},
        "platform":          {"type": "string",  "optional": False},
        "node_version":      {"type": "string",  "optional": True},
        "python_version":    {"type": "string",  "optional": True},
    },
    "session_end": {
        "session_id":  {"type": "string", "optional": False},
        "occurred_at": {"type": "string", "optional": False},
    },
    "analysis_completed": {
        "session_id":            {"type": "string",  "optional": False},
        "occurred_at":           {"type": "string",  "optional": False},
        "report_fingerprint":    {"type": "string",  "optional": False},
        "dataset_fingerprint":   {"type": "string",  "optional": False},
        "profile_fingerprint":   {"type": "string",  "optional": False},
        "started_at":            {"type": "string",  "optional": False},
        "completed_at":          {"type": "string",  "optional": False},
        "duration_ms":           {"type": "integer", "optional": False},
        "trigger":               {"type": "string",  "optional": False},
        "input_source":          {"type": "string",  "optional": False},
        "cache_outcome":         {"type": "string",  "optional": False},
        "score":                 {"type": "integer", "optional": False},
        "grade":                 {"type": "string",  "optional": False},
        "ingredients_total":     {"type": "integer", "optional": False},
        "ingredients_matched":   {"type": "integer", "optional": False},
        "ingredients_fuzzy":     {"type": "integer", "optional": False},
        "ingredients_unmatched": {"type": "integer", "optional": False},
        "coverage":              {"type": "number",  "optional": False},
        "nova_estimate":         {"type": "integer", "optional": True},
        "spawn_latency_ms":      {"type": "integer", "optional": True},
        "engine_latency_ms":     {"type": "integer", "optional": True},
        "llm_status":            {"type": "string",  "optional": False},
        "llm_latency_ms":        {"type": "integer", "optional": True},
        "alert_count":           {"type": "integer", "optional": False},
        "highest_alert_level":   {"type": "string",  "optional": True},
        "breakdown":             {"type": "array:score_breakdown_row",     "optional": False},
        "lineage":               {"type": "array:ingredient_lineage_row",  "optional": False},
        "alerts":                {"type": "array:alert_row",               "optional": False},
        "dataset_snapshot":      {"type": "object:dataset_snapshot",       "optional": True},
        "profile_snapshot":      {"type": "object:profile_snapshot",       "optional": False},
    },
    "ui_event": {
        "session_id":         {"type": "string", "optional": False},
        "occurred_at":        {"type": "string", "optional": False},
        "event_type":         {"type": "string", "optional": False},
        "report_fingerprint": {"type": "string", "optional": True},
        "payload":            {"type": "string", "optional": True},
    },
    "collector_health": {
        "session_id":        {"type": "string",  "optional": False},
        "window_started_at": {"type": "string",  "optional": False},
        "window_ended_at":   {"type": "string",  "optional": False},
        "events_enqueued":   {"type": "integer", "optional": False},
        "events_flushed":    {"type": "integer", "optional": False},
        "events_dropped":    {"type": "integer", "optional": False},
        "flush_errors":      {"type": "integer", "optional": False},
    },
    # ---------- nested objects ----------
    "score_breakdown_row": {
        "component_key": {"type": "string",  "optional": False},
        "points":        {"type": "number",  "optional": False},
        "max_magnitude": {"type": "number",  "optional": False},
        "cap_reached":   {"type": "boolean", "optional": False},
        "reason_count":  {"type": "integer", "optional": False},
    },
    "ingredient_lineage_row": {
        "ingredient_path":            {"type": "string",       "optional": False},
        "raw_text_hash":              {"type": "string",       "optional": False},
        "raw_text":                   {"type": "string",       "optional": True},
        "normalized_text":            {"type": "string",       "optional": True},
        "conjunction_split":          {"type": "boolean",      "optional": False},
        "status":                     {"type": "string",       "optional": False},
        "method":                     {"type": "string",       "optional": True},
        "confidence":                 {"type": "number",       "optional": True},
        "entry_id":                   {"type": "string",       "optional": True},
        "entry_source":               {"type": "string",       "optional": True},
        "nova":                       {"type": "integer",      "optional": True},
        "flags":                      {"type": "array:string", "optional": True},
        "estimated_share":            {"type": "number",       "optional": True},
        "nearest_candidate_entry_id": {"type": "string",       "optional": True},
        "nearest_candidate_distance": {"type": "number",       "optional": True},
    },
    "alert_row": {
        "alert_id": {"type": "string", "optional": False},
        "level":    {"type": "string", "optional": False},
    },
    "dataset_snapshot": {
        "dataset_fingerprint":  {"type": "string",                        "optional": False},
        "dataset_version":      {"type": "string",                        "optional": False},
        "built_at":             {"type": "string",                        "optional": False},
        "ingredient_count":     {"type": "integer",                       "optional": False},
        "additive_count":       {"type": "integer",                       "optional": False},
        "heuristic_nova_count": {"type": "integer",                       "optional": False},
        "source_mix":           {"type": "string",                        "optional": False},
        "entries":              {"type": "array:dataset_entry_snapshot",  "optional": False},
    },
    "dataset_entry_snapshot": {
        "entry_id":          {"type": "string",       "optional": False},
        "canonical_name":    {"type": "string",       "optional": False},
        "category":          {"type": "string",       "optional": True},
        "nova":              {"type": "integer",      "optional": True},
        "flags":             {"type": "array:string", "optional": False},
        "source":            {"type": "string",       "optional": False},
        "is_heuristic_nova": {"type": "boolean",      "optional": False},
    },
    "profile_snapshot": {
        "profile_fingerprint":        {"type": "string",  "optional": False},
        "strictness":                 {"type": "string",  "optional": False},
        "prefer_minimally_processed": {"type": "boolean", "optional": False},
        "flag_added_sugars":          {"type": "boolean", "optional": False},
        "dairy_free_focus":           {"type": "boolean", "optional": False},
        "match_threshold":            {"type": "number",  "optional": False},
        "locale":                     {"type": "string",  "optional": False},
        "seen_first_at":              {"type": "string",  "optional": False},
    },
}

TOP_LEVEL_EVENTS: tuple[str, ...] = (
    "session_start",
    "session_end",
    "analysis_completed",
    "ui_event",
    "collector_health",
)


# ---------------------------------------------------------------------------
# Dataclasses (implementation; parity enforced in tests)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ScoreBreakdownRow:
    component_key: str
    points: float
    max_magnitude: float
    cap_reached: bool
    reason_count: int


@dataclass(frozen=True)
class IngredientLineageRow:
    ingredient_path: str
    raw_text_hash: str
    conjunction_split: bool
    status: str
    raw_text: Optional[str] = None
    normalized_text: Optional[str] = None
    method: Optional[str] = None
    confidence: Optional[float] = None
    entry_id: Optional[str] = None
    entry_source: Optional[str] = None
    nova: Optional[int] = None
    flags: Optional[list[str]] = None
    estimated_share: Optional[float] = None
    nearest_candidate_entry_id: Optional[str] = None
    nearest_candidate_distance: Optional[float] = None


@dataclass(frozen=True)
class AlertRow:
    alert_id: str
    level: str


@dataclass(frozen=True)
class DatasetEntrySnapshot:
    entry_id: str
    canonical_name: str
    flags: list[str]
    source: str
    is_heuristic_nova: bool
    category: Optional[str] = None
    nova: Optional[int] = None


@dataclass(frozen=True)
class DatasetSnapshot:
    dataset_fingerprint: str
    dataset_version: str
    built_at: str
    ingredient_count: int
    additive_count: int
    heuristic_nova_count: int
    source_mix: str
    entries: list[DatasetEntrySnapshot]


@dataclass(frozen=True)
class ProfileSnapshot:
    profile_fingerprint: str
    strictness: str
    prefer_minimally_processed: bool
    flag_added_sugars: bool
    dairy_free_focus: bool
    match_threshold: float
    locale: str
    seen_first_at: str


@dataclass(frozen=True)
class SessionStartEvent:
    session_id: str
    occurred_at: str
    extension_version: str
    engine_version: str
    platform: str
    node_version: Optional[str] = None
    python_version: Optional[str] = None


@dataclass(frozen=True)
class SessionEndEvent:
    session_id: str
    occurred_at: str


@dataclass(frozen=True)
class AnalysisCompletedEvent:
    session_id: str
    occurred_at: str
    report_fingerprint: str
    dataset_fingerprint: str
    profile_fingerprint: str
    started_at: str
    completed_at: str
    duration_ms: int
    trigger: str
    input_source: str
    cache_outcome: str
    score: int
    grade: str
    ingredients_total: int
    ingredients_matched: int
    ingredients_fuzzy: int
    ingredients_unmatched: int
    coverage: float
    llm_status: str
    alert_count: int
    breakdown: list[ScoreBreakdownRow]
    lineage: list[IngredientLineageRow]
    alerts: list[AlertRow]
    profile_snapshot: ProfileSnapshot
    nova_estimate: Optional[int] = None
    spawn_latency_ms: Optional[int] = None
    engine_latency_ms: Optional[int] = None
    llm_latency_ms: Optional[int] = None
    highest_alert_level: Optional[str] = None
    dataset_snapshot: Optional[DatasetSnapshot] = None


@dataclass(frozen=True)
class UiEvent:
    session_id: str
    occurred_at: str
    event_type: str
    report_fingerprint: Optional[str] = None
    payload: Optional[str] = None


@dataclass(frozen=True)
class CollectorHealthEvent:
    session_id: str
    window_started_at: str
    window_ended_at: str
    events_enqueued: int
    events_flushed: int
    events_dropped: int
    flush_errors: int


# Map catalog name -> dataclass. Kept in a module-level dict so the parity
# test can iterate without hardcoding.
DATACLASS_BY_CATALOG_KEY: dict[str, type] = {
    "session_start": SessionStartEvent,
    "session_end": SessionEndEvent,
    "analysis_completed": AnalysisCompletedEvent,
    "ui_event": UiEvent,
    "collector_health": CollectorHealthEvent,
    "score_breakdown_row": ScoreBreakdownRow,
    "ingredient_lineage_row": IngredientLineageRow,
    "alert_row": AlertRow,
    "dataset_snapshot": DatasetSnapshot,
    "dataset_entry_snapshot": DatasetEntrySnapshot,
    "profile_snapshot": ProfileSnapshot,
}


# ---------------------------------------------------------------------------
# Introspection helpers (used by parity tests only)
# ---------------------------------------------------------------------------


def _is_optional(tp: Any) -> bool:
    return get_origin(tp) is Union and type(None) in get_args(tp)


def dataclass_field_names(cls: type) -> list[str]:
    return [f.name for f in fields(cls)]


def dataclass_field_is_optional(cls: type, name: str) -> bool:
    for f in fields(cls):
        if f.name == name:
            return _is_optional(f.type) if not isinstance(f.type, str) else f.type.startswith("Optional[")
    raise KeyError(name)
