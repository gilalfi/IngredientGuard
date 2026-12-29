"""Layer 2: dataset matcher.

Resolution order for a leaf ingredient (first hit wins, all deterministic):
  1. E-number / INS code            -> exact additive, then additive family (E472e -> E472)
  2. exact alias of the label text   -> "exact" (primary name) or "synonym"
  3. contextual variants             -> detail-combined ("vegetable oil (palm)" -> "palm oil"),
                                        parent-combined ("flour (wheat, rye)" -> "rye flour"),
                                        qualifier-stripped ("organic cane sugar" -> "cane sugar"),
                                        singularized, detail-only
  4. fuzzy similarity >= threshold   -> "fuzzy", with the similarity as confidence
  5. otherwise                       -> UNMATCHED, with the nearest candidates listed for review only

UNMATCHED items never receive dataset attributes: the engine does not invent matches.
"""
from __future__ import annotations

import difflib
from dataclasses import dataclass, field

from .locales import ENGLISH, LocaleContext
from .normalize import e_number_fallbacks, last_token, singularize_phrase
from .parser import ParsedIngredient, assign_paths
from .store import DatasetStore, Entry

MATCHED = "MATCHED"
FUZZY = "FUZZY"
UNMATCHED = "UNMATCHED"

DEFAULT_THRESHOLD = 0.86
FUZZY_MIN_CHARS = 4
CANDIDATE_FLOOR = 0.55
MAX_CANDIDATES = 5


@dataclass
class MatchResult:
    status: str
    method: str | None = None
    confidence: float = 0.0
    entry: Entry | None = None
    matched_alias: str | None = None
    candidates: list[dict] = field(default_factory=list)

    @property
    def is_matched(self) -> bool:
        return self.entry is not None

    def to_dict(self) -> dict:
        return {
            "status": self.status,
            "method": self.method,
            "confidence": self.confidence,
            "matched_alias": self.matched_alias,
            "entry": self.entry.to_dict() if self.entry else None,
            "candidates": self.candidates,
        }

    def to_lineage_fields(self) -> dict:
        """Subset of match data used for telemetry lineage rows.

        Only called from the telemetry branch of analyze_text, so regular
        reports are byte-identical whether this helper exists or not.
        """
        entry = self.entry
        nearest_id: str | None = None
        nearest_distance: float | None = None
        if self.status == UNMATCHED and self.candidates:
            top = self.candidates[0]
            nearest_id = top.get("id")
            score = top.get("score")
            if isinstance(score, (int, float)):
                nearest_distance = round(1.0 - float(score), 4)
        return {
            "status": self.status,
            "method": self.method,
            "confidence": self.confidence if self.confidence else None,
            "entry_id": entry.id if entry else None,
            "entry_source": entry.source if entry else None,
            "nova": entry.nova if entry else None,
            "flags": list(entry.flags) if entry else None,
            "nearest_candidate_entry_id": nearest_id,
            "nearest_candidate_distance": nearest_distance,
        }


def similarity(a: str, b: str) -> float:
    direct = difflib.SequenceMatcher(None, a, b).ratio()
    sa, sb = " ".join(sorted(a.split())), " ".join(sorted(b.split()))
    token_sorted = difflib.SequenceMatcher(None, sa, sb).ratio() if (sa, sb) != (a, b) else direct
    return round(max(direct, token_sorted), 4)


def _variants(node: ParsedIngredient, parent: ParsedIngredient | None, ctx: LocaleContext = ENGLISH) -> list[tuple[str, str]]:
    out = _english_variants(node, parent, ctx)
    if not ctx.locales:
        return out
    seen = {t for t, _ in out}
    localized = []
    for text, _ in out:
        for candidate in (text, ctx.strip_qualifiers(text)):
            english = ctx.canonical(candidate)
            if english and english not in seen:
                seen.add(english)
                localized.append((english, "locale_synonym"))
    # Local-language terms are tried right after the literal text, before English fallbacks.
    return out[:1] + localized + out[1:]


def _english_variants(node: ParsedIngredient, parent: ParsedIngredient | None, ctx: LocaleContext) -> list[tuple[str, str]]:
    base = node.normalized
    out: list[tuple[str, str]] = []
    detail = node.detail
    if detail:
        out.append((f"{detail} {base}", "detail_combined"))
        out.append((f"{detail} {last_token(base)}", "detail_combined"))
    out.append((base, "exact"))
    if parent is not None and parent.role == "group" and parent.normalized:
        parent_singular = singularize_phrase(parent.normalized)
        out.append((f"{base} {last_token(parent_singular)}", "parent_combined"))
        out.append((f"{base} {parent_singular}", "parent_combined"))
        out.append((f"{base} {parent.normalized}", "parent_combined"))
    stripped = ctx.strip_qualifiers(base)
    if stripped and stripped != base:
        out.append((stripped, "qualifier_stripped"))
    for text, _ in list(out):
        singular = singularize_phrase(text)
        if singular != text:
            out.append((singular, "singularized"))
    if detail:
        out.append((detail, "detail_only"))
    seen: set[str] = set()
    unique = []
    for text, method in out:
        text = text.strip()
        if text and text not in seen:
            seen.add(text)
            unique.append((text, method))
    return unique


def match_ingredient(
    node: ParsedIngredient,
    store: DatasetStore,
    threshold: float = DEFAULT_THRESHOLD,
    parent: ParsedIngredient | None = None,
    ctx: LocaleContext = ENGLISH,
) -> MatchResult:
    if node.e_number:
        for i, code in enumerate(e_number_fallbacks(node.e_number)):
            entry = store.get_additive(code)
            if entry is not None:
                method = "e_number" if i == 0 else "e_number_family"
                return MatchResult(MATCHED, method, 1.0 if i == 0 else 0.9, entry, code.lower())

    variants = _variants(node, parent, ctx)

    # Exact path. When the store exposes `batch_exact` (PostgresStore)
    # resolve every variant in one round-trip; otherwise fall back to
    # the per-variant `resolve_alias` path (DatasetStore / SQLite).
    # Either way the FIRST matching variant in the declared variant
    # order wins, so results stay byte-identical between backends.
    if hasattr(store, "batch_exact"):
        batch = store.batch_exact([t for t, _m in variants])
        for text, method in variants:
            hit = batch.get(text)
            if hit is None:
                continue
            entry_id, primary = hit
            entry = store.entries[entry_id]
            if method == "exact" and not primary:
                method = "synonym"
            confidence = 1.0 if method in ("exact", "synonym") else 0.95
            return MatchResult(MATCHED, method, confidence, entry, text)
    else:
        for text, method in variants:
            hit = store.resolve_alias(text)
            if hit is None:
                continue
            entry, primary = hit
            if method == "exact" and not primary:
                method = "synonym"
            confidence = 1.0 if method in ("exact", "synonym") else 0.95
            return MatchResult(MATCHED, method, confidence, entry, text)

    fuzzy_methods = ("exact", "qualifier_stripped", "singularized", "locale_synonym")
    candidates = _fuzzy_candidates(store, [t for t, m in variants if m in fuzzy_methods])
    if candidates and candidates[0]["score"] >= threshold:
        best = candidates[0]
        return MatchResult(FUZZY, "fuzzy", best["score"], store.entries[best["id"]], best["alias"], candidates)
    return MatchResult(UNMATCHED, None, 0.0, None, None, candidates)


def _fuzzy_candidates(store: DatasetStore, queries: list[str]) -> list[dict]:
    """Collect fuzzy candidates across a list of query variants.

    When the store exposes `fuzzy_candidates(needle, threshold, limit)`
    (PostgresStore), use it so the pg_trgm GIN index does the heavy
    lifting. Falls back to the difflib-based pool scan that
    DatasetStore has always used — producing the same ranking given
    the same candidate set.
    """
    best: dict[str, tuple[float, str]] = {}
    use_store_api = hasattr(store, "fuzzy_candidates")
    for query in queries:
        if len(query.replace(" ", "")) < FUZZY_MIN_CHARS:
            continue
        if use_store_api:
            # pg_trgm path. The score is already a similarity in [0, 1];
            # we re-run `similarity` so DatasetStore- and
            # PostgresStore-sourced rankings agree.
            for alias, _entry_id, _trgm_score in store.fuzzy_candidates(  # type: ignore[attr-defined]
                query, threshold=CANDIDATE_FLOOR, limit=10
            ):
                score = similarity(query, alias)
                if score < CANDIDATE_FLOOR:
                    continue
                entry_id = store.aliases[alias][0]
                current = best.get(entry_id)
                if current is None or score > current[0] or (score == current[0] and alias < current[1]):
                    best[entry_id] = (score, alias)
            continue
        pool = set(difflib.get_close_matches(query, store.fuzzy_names, n=10, cutoff=CANDIDATE_FLOOR))
        sorted_query = " ".join(sorted(query.split()))
        for key in difflib.get_close_matches(sorted_query, store.sorted_token_keys, n=10, cutoff=CANDIDATE_FLOOR):
            pool.update(store.sorted_token_index[key])
        for alias in pool:
            score = similarity(query, alias)
            if score < CANDIDATE_FLOOR:
                continue
            entry_id = store.aliases[alias][0]
            current = best.get(entry_id)
            if current is None or score > current[0] or (score == current[0] and alias < current[1]):
                best[entry_id] = (score, alias)
    ranked = sorted(best.items(), key=lambda kv: (-kv[1][0], kv[1][1], kv[0]))[:MAX_CANDIDATES]
    return [
        {"id": entry_id, "name": store.entries[entry_id].name, "alias": alias, "score": score,
         "type": store.entries[entry_id].type}
        for entry_id, (score, alias) in ranked
    ]


def collapse_conjunctions(items: list[ParsedIngredient], store: DatasetStore, ctx: LocaleContext = ENGLISH) -> list[str]:
    """Layer-2 half of conjunction handling: a proposed "A and B" split is undone when the whole
    phrase is itself a dataset alias (e.g. "live and active cultures"). Returns explanatory notes."""
    notes: list[str] = []

    def walk(nodes: list[ParsedIngredient]) -> None:
        for node in nodes:
            if node.conjunction and node.children:
                whole = ParsedIngredient(raw=node.raw, normalized=node.normalized, start=node.start, end=node.end)
                if any(store.resolve_alias(text) for text, _ in _variants(whole, None, ctx)):
                    node.children = []
                    node.role = "leaf"
                    notes.append(f"'{node.raw}' kept as one ingredient (known dataset name).")
            walk(node.children)

    walk(items)
    assign_paths(items)
    return notes
