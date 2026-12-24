"""Orchestrates the four layers and assembles the report (the JSON contract consumed by the extension)."""
from __future__ import annotations

import copy
import hashlib
import json
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import TYPE_CHECKING

from . import ENGINE_NAME, __version__
from .alternatives import evaluate_tips, load_tips, recommend_products
from .errors import InputError
from .llm import LLMConfig, Transport, run_verifier
from .locales import LocaleContext, resolve_locales
from .matcher import DEFAULT_THRESHOLD, FUZZY, MATCHED, UNMATCHED, collapse_conjunctions, match_ingredient
from .parser import ParseResult, iter_leaves, iter_nodes, parse_ingredients
from .product_input import ProductInfo
from .scoring import HealthProfile, ScoredLeaf, assign_weights, breakdown_row_from_component, score_leaves
from .store import DatasetStore

if TYPE_CHECKING:
    from .telemetry.context import TelemetryContext

REPORT_SCHEMA_VERSION = 1

_ALERT_LEVEL_ORDER = {"info": 1, "warn": 2, "medium": 2, "high": 3}


@dataclass
class AnalysisOptions:
    threshold: float = DEFAULT_THRESHOLD
    profile: HealthProfile = field(default_factory=HealthProfile)
    llm: LLMConfig = field(default_factory=LLMConfig)
    alternatives_path: Path | None = None
    catalog_dir: Path | None = None
    llm_transport: Transport | None = None
    locale: str = "auto"  # "auto" | "en" | "he" | "en,he" (see locales.py)

    @classmethod
    def for_dataset(cls, dataset_path: str | Path, **kwargs) -> "AnalysisOptions":
        """Sample-layout defaults: alternatives.json and products/ next to the dataset, if present."""
        base = Path(dataset_path)
        base = base if base.is_dir() else base.parent
        alt = base / "alternatives.json"
        cat = base / "products"
        kwargs.setdefault("alternatives_path", alt if alt.exists() else None)
        kwargs.setdefault("catalog_dir", cat if cat.is_dir() else None)
        return cls(**kwargs)


def _score(text: str, store: DatasetStore, threshold: float, profile: HealthProfile, locale: str = "auto"):
    if not 0.5 <= threshold <= 1.0:
        raise InputError(f"Match threshold {threshold} is out of range.", hint="Use a value between 0.5 and 1.0.")
    ctx = resolve_locales(locale, text)
    parsed = parse_ingredients(text, ctx)
    conjunction_notes = collapse_conjunctions(parsed.items, store, ctx)
    leaf_pairs = list(iter_leaves(parsed.items))
    if not leaf_pairs:
        raise InputError(
            "No ingredients found in the input.",
            hint="Provide an ingredient list such as 'Ingredients: oats, honey, salt'.",
        )
    weights = assign_weights(parsed.items)
    leaves = [
        ScoredLeaf(node=node, match=match_ingredient(node, store, threshold, parent, ctx), weight=weights[node.path], position=i)
        for i, (node, parent) in enumerate(leaf_pairs)
    ]
    return parsed, leaves, score_leaves(leaves, profile), ctx, conjunction_notes


def analyze_text(
    text: str,
    store: DatasetStore,
    options: AnalysisOptions | None = None,
    product: ProductInfo | None = None,
    source: str = "text",
    telemetry: "TelemetryContext | None" = None,
) -> dict:
    options = options or AnalysisOptions()
    product = product or ProductInfo()
    started_at = _iso_utc_now() if telemetry is not None else None
    engine_t0 = time.perf_counter_ns() if telemetry is not None else 0
    parsed, leaves, result, ctx, conjunction_notes = _score(text, store, options.threshold, options.profile, options.locale)

    summary = _summary(leaves)
    tips = evaluate_tips(load_tips(options.alternatives_path), leaves, result["breakdown"], summary, options.profile)
    cache_key = (store.fingerprint, options.threshold, options.locale, tuple(sorted(options.profile.to_dict().items())))

    def score_catalog(product_text: str) -> tuple[int, str]:
        _, _, r, _, _ = _score(product_text, store, options.threshold, options.profile, options.locale)
        return r["score"], r["grade"]

    products = recommend_products(options.catalog_dir, product.category, result["score"], product.name,
                                  score_catalog, cache_key)

    report = {
        "schema_version": REPORT_SCHEMA_VERSION,
        "engine": {
            "name": ENGINE_NAME,
            "version": __version__,
            "dataset_version": store.version,
            "fingerprint": _fingerprint(text, store, options, ctx),
        },
        "input": {"source": source, "text": text, "direction": text_direction(text), **product.to_dict()},
        "settings": {"threshold": options.threshold, "profile": options.profile.to_dict(), "locales": ctx.codes},
        "score": result["score"],
        "grade": result["grade"],
        "alerts": result["alerts"],
        "summary": summary,
        "breakdown": result["breakdown"],
        "ingredients": _rows(parsed, leaves),
        "statements": parsed.statements,
        "warnings": parsed.warnings,
        "notes": _notes(summary) + conjunction_notes,
        "alternatives": {"tips": tips, "products": products},
    }
    unmatched = [
        {"raw": l.node.raw, "normalized": l.node.normalized, "candidates": l.match.candidates}
        for l in leaves if l.match.status == UNMATCHED
    ]
    llm_view = copy.deepcopy({k: report[k] for k in ("score", "grade", "alerts", "summary", "notes")})
    llm_view["top_penalties"] = [
        {"component": c["label"], "points": c["points"]}
        for c in sorted(result["breakdown"], key=lambda c: c["points"]) if c["points"] < 0
    ][:4]
    llm_view["unmatched"] = [u["raw"] for u in unmatched]
    llm_t0 = time.perf_counter_ns() if telemetry is not None else 0
    report["llm"] = run_verifier(llm_view, copy.deepcopy(unmatched), options.llm, options.llm_transport)
    llm_ns = (time.perf_counter_ns() - llm_t0) if telemetry is not None else 0

    if telemetry is not None:
        engine_ns = time.perf_counter_ns() - engine_t0
        _emit_analysis_event(
            telemetry=telemetry,
            report=report,
            leaves=leaves,
            summary=summary,
            options=options,
            store=store,
            ctx=ctx,
            started_at=started_at or _iso_utc_now(),
            engine_ns=engine_ns,
            llm_ns=llm_ns,
        )
    return report


def _emit_analysis_event(
    *,
    telemetry: "TelemetryContext",
    report: dict,
    leaves: list[ScoredLeaf],
    summary: dict,
    options: AnalysisOptions,
    store: DatasetStore,
    ctx: LocaleContext,
    started_at: str,
    engine_ns: int,
    llm_ns: int,
) -> None:
    """Build and emit a single AnalysisCompletedEvent. Never raises past the
    collector; the collector itself swallows sink errors (Step 4)."""
    try:
        completed_at = _iso_utc_now()
        engine_latency_ms = max(0, engine_ns // 1_000_000)
        llm_status = report["llm"].get("status") or "disabled"
        llm_latency_ms: int | None = None
        if llm_status != "disabled":
            llm_latency_ms = max(0, llm_ns // 1_000_000)
        alerts = report["alerts"]
        breakdown_rows = [breakdown_row_from_component(c) for c in report["breakdown"]]
        lineage_rows = _lineage_rows(leaves, telemetry.capture_raw_text)
        alert_rows = [{"alert_id": a["id"], "level": a["level"]} for a in alerts]
        profile_fp = _profile_fingerprint(options.profile, options.threshold, ",".join(ctx.codes))
        event: dict = {
            "type": "analysis_completed",
            "session_id": telemetry.session_id,
            "occurred_at": completed_at,
            "report_fingerprint": report["engine"]["fingerprint"],
            "dataset_fingerprint": store.fingerprint,
            "profile_fingerprint": profile_fp,
            "started_at": started_at,
            "completed_at": completed_at,
            "duration_ms": engine_latency_ms + (llm_latency_ms or 0),
            "trigger": telemetry.trigger,
            "input_source": telemetry.input_source,
            "cache_outcome": telemetry.cache_outcome,
            "score": int(report["score"]),
            "grade": report["grade"],
            "ingredients_total": summary["total"],
            "ingredients_matched": summary["matched"],
            "ingredients_fuzzy": summary["fuzzy"],
            "ingredients_unmatched": summary["unmatched"],
            "coverage": float(summary["coverage"]),
            "nova_estimate": summary["nova_estimate"],
            "spawn_latency_ms": telemetry.spawn_latency_ms,
            "engine_latency_ms": engine_latency_ms,
            "llm_status": llm_status,
            "llm_latency_ms": llm_latency_ms,
            "alert_count": len(alerts),
            "highest_alert_level": _highest_alert_level(alerts),
            "breakdown": breakdown_rows,
            "lineage": lineage_rows,
            "alerts": alert_rows,
            "profile_snapshot": _profile_snapshot(options.profile, options.threshold, ctx, profile_fp, completed_at),
        }
        if telemetry.should_snapshot_dataset(store.fingerprint):
            event["dataset_snapshot"] = _dataset_snapshot(store, leaves, completed_at)
        telemetry.collector.emit(event)
    except Exception:
        # Telemetry must never affect analysis; swallow and move on.
        return


def _lineage_rows(leaves: list[ScoredLeaf], capture_raw_text: bool) -> list[dict]:
    rows: list[dict] = []
    for leaf in leaves:
        raw = leaf.node.raw
        fields = leaf.match.to_lineage_fields()
        row: dict = {
            "ingredient_path": leaf.node.path,
            "raw_text_hash": hashlib.sha256(raw.encode("utf-8")).hexdigest(),
            "conjunction_split": bool(leaf.node.conjunction),
            "estimated_share": round(float(leaf.weight), 6),
            **fields,
        }
        if capture_raw_text:
            row["raw_text"] = raw
            row["normalized_text"] = leaf.node.normalized
        rows.append(row)
    return rows


def _profile_fingerprint(profile: HealthProfile, threshold: float, locale: str) -> str:
    payload = json.dumps(
        {
            "strictness": profile.strictness,
            "prefer_minimally_processed": profile.prefer_minimally_processed,
            "flag_added_sugars": profile.flag_added_sugars,
            "dairy_free_focus": profile.dairy_free_focus,
            "match_threshold": threshold,
            "locale": locale,
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _profile_snapshot(
    profile: HealthProfile, threshold: float, ctx: LocaleContext, fingerprint: str, now_iso: str
) -> dict:
    return {
        "profile_fingerprint": fingerprint,
        "strictness": profile.strictness,
        "prefer_minimally_processed": bool(profile.prefer_minimally_processed),
        "flag_added_sugars": bool(profile.flag_added_sugars),
        "dairy_free_focus": bool(profile.dairy_free_focus),
        "match_threshold": float(threshold),
        "locale": ",".join(ctx.codes),
        "seen_first_at": now_iso,
    }


def _dataset_snapshot(store: DatasetStore, leaves: list[ScoredLeaf], now_iso: str) -> dict:
    """Only the entries this analysis actually touched travel with the event;
    the storage layer upserts them into dim_dataset_entry so FK joins on
    lineage rows resolve."""
    referenced: dict[str, dict] = {}
    heuristic_nova_total = 0
    source_counts: dict[str, int] = {}
    for entry in store.entries.values():
        if "heuristic_nova" in entry.flags:
            heuristic_nova_total += 1
        source_counts[entry.source] = source_counts.get(entry.source, 0) + 1
    for leaf in leaves:
        entry = leaf.match.entry
        if entry is None or entry.id in referenced:
            continue
        referenced[entry.id] = {
            "entry_id": entry.id,
            "canonical_name": entry.name,
            "category": entry.category,
            "nova": entry.nova,
            "flags": list(entry.flags),
            "source": entry.source,
            "is_heuristic_nova": "heuristic_nova" in entry.flags,
        }
    counts = store.counts()
    built_at = ""
    if isinstance(store.meta, dict):
        built_at = str(store.meta.get("built_at") or store.meta.get("generated_at") or "")
    return {
        "dataset_fingerprint": store.fingerprint,
        "dataset_version": store.version,
        "built_at": built_at or now_iso,
        "ingredient_count": int(counts.get("ingredients", 0)),
        "additive_count": int(counts.get("additives", 0)),
        "heuristic_nova_count": heuristic_nova_total,
        "source_mix": json.dumps(source_counts, sort_keys=True),
        "entries": list(referenced.values()),
    }


def _highest_alert_level(alerts: list[dict]) -> str | None:
    if not alerts:
        return None
    return max((a["level"] for a in alerts), key=lambda lvl: _ALERT_LEVEL_ORDER.get(lvl, 0))


def _iso_utc_now() -> str:
    now = datetime.now(timezone.utc)
    return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"


def text_direction(text: str) -> str:
    """Base direction by the first strong character (Unicode bidi rule P2, same as HTML dir="auto")."""
    for ch in text:
        bidi = unicodedata.bidirectional(ch)
        if bidi in ("R", "AL"):
            return "rtl"
        if bidi == "L":
            return "ltr"
    return "ltr"


def _fingerprint(text: str, store: DatasetStore, options: AnalysisOptions, ctx: LocaleContext) -> str:
    payload = json.dumps(
        {"text": text, "dataset": store.fingerprint, "threshold": options.threshold,
         "profile": options.profile.to_dict(), "locales": ctx.codes, "engine": __version__},
        sort_keys=True, ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _summary(leaves: list[ScoredLeaf]) -> dict:
    matched = [l for l in leaves if l.match.entry is not None]
    non_neutral = [l for l in matched if not l.neutral]
    additive_ids = sorted({l.match.entry.id for l in matched if l.match.entry.type == "additive"})
    flags = sorted({f for l in matched for f in l.match.entry.flags})
    return {
        "total": len(leaves),
        "matched": sum(1 for l in leaves if l.match.status == MATCHED),
        "fuzzy": sum(1 for l in leaves if l.match.status == FUZZY),
        "unmatched": sum(1 for l in leaves if l.match.status == UNMATCHED),
        "coverage": round(len(matched) / len(leaves), 3),
        "additives": len(additive_ids),
        "additive_codes": additive_ids,
        "processed": sum(1 for l in non_neutral if l.match.entry.nova >= 3),
        "ultra_processed": sum(1 for l in non_neutral if l.match.entry.nova == 4),
        "nova_estimate": max((l.match.entry.nova for l in non_neutral), default=None),
        "added_sugar_sources": len({l.match.entry.id for l in matched if "added_sugar" in l.match.entry.flags}),
        "flags": flags,
    }


def _notes(summary: dict) -> list[str]:
    notes = []
    if summary["coverage"] < 0.7:
        notes.append(f"Low dataset coverage ({summary['coverage']:.0%}); the score is less reliable.")
    if summary["fuzzy"]:
        notes.append(f"{summary['fuzzy']} ingredient(s) matched by similarity; review them in the table.")
    if summary["unmatched"]:
        notes.append(f"{summary['unmatched']} ingredient(s) not found in the dataset (UNMATCHED); they were not guessed.")
    return notes


def _rows(parsed: ParseResult, leaves: list[ScoredLeaf]) -> list[dict]:
    by_path = {l.node.path: l for l in leaves}
    weights = {l.node.path: l.weight for l in leaves}
    rows = []
    for node, parent in iter_nodes(parsed.items):
        row = {
            "path": node.path,
            "parent": parent.path if parent else None,
            "depth": node.depth,
            "role": node.role,
            "raw": node.raw,
            "normalized": node.normalized,
            "start": node.start,
            "end": node.end,
            "percent": node.percent,
            "e_number": node.e_number,
            "detail": node.detail,
            "conjunction": node.conjunction,
        }
        leaf = by_path.get(node.path)
        if leaf is None:
            row.update(status=node.role.upper(), scored=False, weight=None, method=None, confidence=None,
                       matched_alias=None, entry=None, candidates=[])
        else:
            row.update(scored=True, weight=round(weights[node.path], 4), **leaf.match.to_dict())
        rows.append(row)
    return rows
