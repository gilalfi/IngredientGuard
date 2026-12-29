"""Layer 3: deterministic scoring engine.

score = clamp(100 + sum(component points), 0, 100), where each component contributes a
non-positive penalty (or a non-negative bonus) that is capped, rounded to one decimal and
traceable to individual ingredients. No randomness, clocks or network access are involved,
so identical (input, dataset, profile) triples always produce identical output.
See docs/scoring.md for the full rationale.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass
from decimal import ROUND_HALF_UP, Decimal

from .errors import InputError
from .matcher import UNMATCHED, MatchResult
from .parser import ParsedIngredient

STRICTNESS = {"relaxed": 0.8, "balanced": 1.0, "strict": 1.25}
GRADES = (("A", 80), ("B", 65), ("C", 50), ("D", 35), ("E", 0))
ADDITIVE_RISK_POINTS = {"low": 1.5, "unrated": 2.5, "moderate": 4.0, "high": 8.0}
POSITION_DECAY = 0.7
SUGAR_FAT_FLAGS = frozenset({"added_sugar", "palm_oil", "trans_fat", "refined_oil"})
SUGAR_FAT_THRESHOLD = 0.4  # share of non-neutral composition above which the combined penalty starts
SUGAR_FAT_SLOPE = 30.0  # points at 100% sugar/fat (before strictness, capped at CAPS["sugar_fat_load"])
SUGAR_FAT_ALERT = 0.5  # share at which the "sugar_fat_dominant" badge is raised

CAPS = {
    "processing": 40.0,
    "additives": 30.0,
    "added_sugars": 25.0,
    "fats": 20.0,
    "sugar_fat_load": 25.0,
    "nutrient_flags": 12.0,
    "dairy": 30.0,
    "uncertainty": 15.0,
    "whole_foods": 10.0,
}
LABELS = {
    "processing": "Processing level (NOVA)",
    "additives": "Additives",
    "added_sugars": "Added sugars",
    "fats": "Fat quality",
    "sugar_fat_load": "Sugar + fat dominance",
    "nutrient_flags": "Refined grains & sodium",
    "dairy": "Dairy (profile)",
    "uncertainty": "Unmatched ingredients",
    "whole_foods": "Whole-food bonus",
}


@dataclass(frozen=True)
class HealthProfile:
    prefer_minimally_processed: bool = True
    flag_added_sugars: bool = True
    dairy_free_focus: bool = False
    strictness: str = "balanced"

    @classmethod
    def from_dict(cls, data: dict | None) -> "HealthProfile":
        data = data or {}
        aliases = {
            "preferMinimallyProcessed": "prefer_minimally_processed",
            "flagAddedSugars": "flag_added_sugars",
            "dairyFreeFocus": "dairy_free_focus",
        }
        values = {}
        for key, value in data.items():
            values[aliases.get(key, key)] = value
        strictness = str(values.get("strictness", "balanced")).lower()
        if strictness not in STRICTNESS:
            raise InputError(f"Unknown strictness '{strictness}'.", hint=f"Use one of: {', '.join(STRICTNESS)}.")
        return cls(
            prefer_minimally_processed=bool(values.get("prefer_minimally_processed", True)),
            flag_added_sugars=bool(values.get("flag_added_sugars", True)),
            dairy_free_focus=bool(values.get("dairy_free_focus", False)),
            strictness=strictness,
        )

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ScoredLeaf:
    node: ParsedIngredient
    match: MatchResult
    weight: float
    position: int

    @property
    def flags(self) -> tuple[str, ...]:
        return self.match.entry.flags if self.match.entry else ()

    @property
    def neutral(self) -> bool:
        return "neutral" in self.flags


def round1(value: float) -> float:
    return float(Decimal(repr(value)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))


def grade_for(score: int) -> str:
    for grade, floor in GRADES:
        if score >= floor:
            return grade
    return "E"


# ------------------------------------------------------------------ weights

def assign_weights(items: list[ParsedIngredient]) -> dict[str, float]:
    """Estimate each node's mass share. Declared percentages win; the rest of the mass is spread
    over undeclared items with a geometric decay (labels list ingredients by descending weight)."""
    weights: dict[str, float] = {}
    _distribute(items, 1.0, weights)
    return weights


def _distribute(nodes: list[ParsedIngredient], total: float, out: dict[str, float]) -> None:
    if not nodes:
        return
    known = {i: n.percent / 100.0 for i, n in enumerate(nodes) if n.percent is not None and 0 < n.percent <= 100}
    declared = min(sum(known.values()), 1.0)
    unknown = [i for i in range(len(nodes)) if i not in known]
    remainder = 1.0 - declared
    if unknown and remainder <= 1e-9:
        remainder = 0.01 * len(unknown)
    decay = {i: POSITION_DECAY ** i for i in unknown}
    decay_sum = sum(decay.values()) or 1.0
    raw = {i: known.get(i, 0.0) for i in known}
    for i in unknown:
        raw[i] = remainder * decay[i] / decay_sum
    norm = sum(raw.values()) or 1.0
    for i, node in enumerate(nodes):
        share = total * raw[i] / norm
        out[node.path] = share
        _distribute(node.children, share, out)


# ------------------------------------------------------------------ components

class _Component:
    def __init__(self, key: str, enabled: bool = True, note: str | None = None) -> None:
        self.key = key
        self.enabled = enabled
        self.note = note
        self.raw = 0.0
        self.reasons: list[dict] = []

    def add(self, leaf: ScoredLeaf | None, points: float, detail: str) -> None:
        if points <= 0:
            return
        self.raw += points
        self.reasons.append({
            "path": leaf.node.path if leaf else None,
            "ingredient": leaf.node.raw if leaf else None,
            "points": points,
            "detail": detail,
        })

    def finalize(self, multiplier: float, sign: int) -> dict:
        cap = CAPS[self.key]
        scaled = min(self.raw * multiplier, cap) if self.enabled else 0.0
        factor = scaled / self.raw if self.raw > 0 else 0.0
        points = round1(scaled) * sign
        reasons = []
        for r in self.reasons:
            reasons.append({**r, "points": round1(r["points"] * factor) * sign + 0.0 if self.enabled else 0.0})
        return {
            "key": self.key,
            "label": LABELS[self.key],
            "points": points + 0.0,
            "max": cap,
            "enabled": self.enabled,
            "note": self.note,
            "reasons": reasons,
        }


def _distinct(leaves: list[ScoredLeaf], predicate) -> list[ScoredLeaf]:
    """First occurrence of each matched entry that satisfies `predicate` (label order).

    Used when we want one *reason row* per ingredient. For the
    weight-sensitive components (added_sugars, fats, sugar_fat_load),
    prefer `_aggregate_by_entry` so repeated references to the same
    entry contribute their combined weight rather than only the first
    occurrence's.
    """
    seen: set[str] = set()
    out = []
    for leaf in leaves:
        if leaf.match.entry is None or not predicate(leaf):
            continue
        if leaf.match.entry.id in seen:
            continue
        seen.add(leaf.match.entry.id)
        out.append(leaf)
    return out


def _aggregate_by_entry(leaves: list[ScoredLeaf], predicate) -> list[ScoredLeaf]:
    """Collapse multiple references to the same entry_id into one leaf
    carrying the summed weight. Label order is preserved via the first
    occurrence of each entry.

    Load-bearing for the added-sugars rule and the sugar/fat-load
    combined penalty. Previously a label like "sugar, cane sugar,
    sugar" was being under-counted because `_distinct` kept only the
    first `sugar` leaf and discarded the trailing one's weight.
    """
    representatives: dict[str, ScoredLeaf] = {}
    extra_weight: dict[str, float] = {}
    for leaf in leaves:
        entry = leaf.match.entry
        if entry is None or not predicate(leaf):
            continue
        if entry.id not in representatives:
            representatives[entry.id] = leaf
            extra_weight[entry.id] = 0.0
        else:
            extra_weight[entry.id] += leaf.weight
    out: list[ScoredLeaf] = []
    for entry_id, representative in representatives.items():
        total_weight = representative.weight + extra_weight[entry_id]
        if extra_weight[entry_id] == 0.0:
            out.append(representative)
        else:
            # Build a new ScoredLeaf with the summed weight; the
            # original node/match objects are shared (read-only).
            out.append(ScoredLeaf(
                node=representative.node,
                match=representative.match,
                weight=total_weight,
                position=representative.position,
            ))
    return out


def score_leaves(leaves: list[ScoredLeaf], profile: HealthProfile) -> dict:
    mult = STRICTNESS[profile.strictness]
    matched = [l for l in leaves if l.match.entry is not None]
    scored = [l for l in matched if not l.neutral]

    # Processing: weighted mean NOVA of matched, non-neutral leaves; each leaf's share is reported.
    processing = _Component("processing", note="Weighted toward minimally processed foods" if profile.prefer_minimally_processed else None)
    proc_mult = 1.4 if profile.prefer_minimally_processed else 1.0
    total_w = sum(l.weight for l in scored)
    if total_w > 0:
        for l in scored:
            nova = l.match.entry.nova
            if nova > 1:
                processing.add(l, (l.weight / total_w) * (nova - 1) / 3 * 25 * proc_mult, f"NOVA {nova}")
    ultra = [l for l in scored if l.match.entry.nova == 4]
    if ultra:
        processing.add(None, 5 * proc_mult, f"{len(ultra)} ultra-processing marker(s) present")

    additives = _Component("additives")
    for l in _distinct(matched, lambda x: x.match.entry.type == "additive"):
        risk = l.match.entry.risk or "unrated"
        additives.add(l, ADDITIVE_RISK_POINTS.get(risk, 2.5), f"{l.match.entry.id} {l.match.entry.name} ({l.match.entry.function}, {risk} concern)")

    sugars = _Component("added_sugars", enabled=profile.flag_added_sugars,
                        note=None if profile.flag_added_sugars else "Disabled by profile (flagAddedSugars = false)")
    # Aggregate so repeated sugar references (e.g. "sugar, cane sugar,
    # sugar") contribute their combined weight to the ~% share text.
    sugar_leaves = _aggregate_by_entry(matched, lambda x: "added_sugar" in x.flags)
    for l in sugar_leaves:
        sugars.add(l, 4 + l.weight * 60, f"added sugar, ~{l.weight * 100:.0f}% est. share")
    first_scored = next((l for l in leaves if not l.neutral), None)
    if first_scored is not None and "added_sugar" in first_scored.flags:
        sugars.add(first_scored, 6, "added sugar is the main ingredient")
    if len(sugar_leaves) >= 3:
        sugars.add(None, 4, f"{len(sugar_leaves)} distinct sugar sources (sugar splitting)")

    fats = _Component("fats")
    for l in _distinct(matched, lambda x: bool({"trans_fat", "palm_oil", "refined_oil"} & set(x.flags))):
        if "trans_fat" in l.flags:
            fats.add(l, 12, "hydrogenated fat (trans fat source)")
        elif "palm_oil" in l.flags:
            fats.add(l, 6, "palm oil (high saturated fat)")
        else:
            fats.add(l, 1.5, "refined seed/vegetable oil")

    # Combined sugar + fat dominance: individually capped components understate products that are
    # *mostly* sugar and refined/palm fat (short lists especially), so their joint share is penalized.
    load_flags = SUGAR_FAT_FLAGS if profile.flag_added_sugars else SUGAR_FAT_FLAGS - {"added_sugar"}
    load = _Component("sugar_fat_load", note=(
        f"Applies when added sugars + refined/palm/hydrogenated fats exceed {SUGAR_FAT_THRESHOLD:.0%} of the estimated composition"
        + ("" if profile.flag_added_sugars else " (sugars excluded: flagAddedSugars = false)")
    ))
    load_leaves = [l for l in scored if load_flags & set(l.flags)]
    load_share = sum(l.weight for l in load_leaves) / total_w if total_w > 0 else 0.0
    if load_share > SUGAR_FAT_THRESHOLD:
        load_points = (load_share - SUGAR_FAT_THRESHOLD) / (1 - SUGAR_FAT_THRESHOLD) * SUGAR_FAT_SLOPE
        load_weight = sum(l.weight for l in load_leaves)
        for l in load_leaves:
            load.add(l, load_points * l.weight / load_weight, f"~{l.weight / total_w * 100:.0f}% of a {load_share:.0%} sugar/fat load")

    nutrients = _Component("nutrient_flags")
    for l in _aggregate_by_entry(matched, lambda x: "refined_grain" in x.flags):
        nutrients.add(l, l.weight * 12, f"refined grain, ~{l.weight * 100:.0f}% est. share")
    for l in _distinct(matched, lambda x: "sodium" in x.flags and x.match.entry.type == "ingredient"):
        nutrients.add(l, 2 + (3 if l.position < 3 else 0), "sodium source" + (" in top 3 ingredients" if l.position < 3 else ""))

    dairy = _Component("dairy", enabled=profile.dairy_free_focus,
                       note=None if profile.dairy_free_focus else "Only applies with dairyFreeFocus")
    for l in _distinct(matched, lambda x: "dairy" in x.flags):
        dairy.add(l, 10, "dairy ingredient")

    uncertainty = _Component("uncertainty", note="Unknown items are neither assumed safe nor harmful; a small, capped penalty reflects lower confidence.")
    for l in leaves:
        if l.match.status == UNMATCHED:
            uncertainty.add(l, 1.5 + l.weight * 15, "not found in dataset")

    bonus = _Component("whole_foods")
    for l in scored:
        if {"whole_food", "whole_grain"} & set(l.flags) and l.match.entry.nova == 1:
            bonus.add(l, (l.weight / total_w) * 8, "whole food / whole grain")
    if first_scored is not None and first_scored.match.entry is not None and {"whole_food", "whole_grain"} & set(first_scored.flags):
        bonus.add(first_scored, 2, "first ingredient is a whole food")
    has_whole_food = any({"whole_food", "whole_grain"} & set(l.flags) for l in scored)
    if (scored and has_whole_food and load_share <= SUGAR_FAT_THRESHOLD and len(leaves) <= 6
            and all(l.match.entry.nova <= 2 for l in scored)
            and not any(l.match.status == UNMATCHED for l in leaves)):
        bonus.add(None, 5, "short list of minimally processed whole foods")

    components = [c.finalize(mult, -1) for c in (processing, additives, sugars, fats, load, nutrients, dairy, uncertainty)]
    components.append(bonus.finalize(1.0, 1))
    total = 100 + sum(c["points"] for c in components)
    score = int(Decimal(repr(round1(total))).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    score = max(0, min(100, score))
    alerts = _alerts(matched, load_leaves, load_share, len(leaves))
    return {"score": score, "grade": grade_for(score), "breakdown": components, "multiplier": mult, "alerts": alerts}


def breakdown_row_from_component(component: dict) -> dict:
    """Telemetry projection of a score-breakdown entry.

    `cap_reached` is derived from the already-rounded `points` so this helper
    does not need to run inside the scorer and the public report is unchanged.
    Only called from the telemetry branch of analyze_text.
    """
    max_magnitude = float(component["max"])
    points = float(component["points"])
    enabled = bool(component.get("enabled", True))
    cap_reached = enabled and (abs(points) + 0.05 >= max_magnitude)
    return {
        "component_key": component["key"],
        "points": points,
        "max_magnitude": max_magnitude,
        "cap_reached": bool(cap_reached),
        "reason_count": len(component.get("reasons", [])),
    }


def _alerts(matched: list[ScoredLeaf], load_leaves: list[ScoredLeaf], load_share: float, leaf_count: int) -> list[dict]:
    """Badges for patterns a single number can hide. Purely derived from the same deterministic data."""
    alerts = []
    if load_share >= SUGAR_FAT_ALERT:
        kinds = []
        if any("added_sugar" in l.flags for l in load_leaves):
            kinds.append("added sugar")
        if any((SUGAR_FAT_FLAGS - {"added_sugar"}) & set(l.flags) for l in load_leaves):
            kinds.append("refined/palm fat")
        lead = "Short list dominated by" if leaf_count <= 5 else "Dominated by"
        alerts.append({
            "id": "sugar_fat_dominant", "level": "high",
            "message": f"{lead} {' and '.join(kinds)}: ~{load_share:.0%} of the estimated composition.",
        })
    trans = sorted({l.match.entry.name for l in matched if "trans_fat" in l.match.entry.flags})
    if trans:
        alerts.append({"id": "trans_fat", "level": "high", "message": f"Contains hydrogenated fat: {', '.join(trans)}."})
    high = sorted({f"{l.match.entry.id} {l.match.entry.name}" for l in matched
                   if l.match.entry.type == "additive" and l.match.entry.risk == "high"})
    if high:
        alerts.append({"id": "high_concern_additives", "level": "medium", "message": f"High-concern additive tier: {', '.join(high)}."})
    return alerts
