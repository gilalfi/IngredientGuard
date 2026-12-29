"""Layer 1: ingredient-list parser.

Turns free label text into a tree of `ParsedIngredient` nodes. Every node keeps the exact
`raw` substring and its `[start, end)` offsets into the original text, so downstream
consumers (reports, editor diagnostics) can always point back at what the label said.

The parser never consults the dataset. Where a decision needs data — e.g. whether
"salt and pepper" is two ingredients or "live and active cultures" is one — the parser only
*proposes* a split (`conjunction=True`) and Layer 2 (`matcher.collapse_conjunctions`) decides.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .errors import InputError
from .locales import ENGLISH, LocaleContext
from .normalize import find_e_number, normalize_text, parse_percent, singularize_phrase

MAX_INPUT_CHARS = 20_000

_OPEN = "([{"
_CLOSE = ")]}"

CLASS_LABELS = frozenset({
    "emulsifier", "emulsifying salt", "stabilizer", "thickener", "thickening agent", "preservative",
    "antioxidant", "acidity regulator", "acid", "acidulant", "acidifier", "raising agent", "leavening",
    "leavening agent", "leavener", "color", "coloring", "food coloring", "coloring agent", "sweetener",
    "flavor enhancer", "gelling agent", "humectant", "anti caking agent", "anticaking agent",
    "firming agent", "glazing agent", "flour treatment agent", "dough conditioner", "sequestrant",
    "bulking agent", "vitamin", "mineral", "vitamins and mineral", "emulsifier and stabilizer",
    "stabilizer and thickener", "anti foaming agent", "antifoaming agent", "carrier", "propellant",
})
INGREDIENT_LABELS = frozenset({"ingredient", "ingredients", "ingredients list", "zutaten", "ingredientes"})

# Multi-word names that contain "and" but denote ONE ingredient. Dataset aliases are also
# protected (Layer 2 collapses a proposed split when the whole phrase is a known alias).
PROTECTED_CONJUNCTIONS = (
    "sweet and sour", "salt and vinegar", "sour cream and onion", "fruit and nut", "macaroni and cheese",
    "fish and chips", "bread and butter", "mono and diglycerides", "mono and di glycerides",
    "monoglycerides and diglycerides", "live and active cultures", "vitamins and minerals",
)
_PROTECTED_RE = re.compile(r"\b(?:" + "|".join(re.escape(p) for p in PROTECTED_CONJUNCTIONS) + r")\b")
_CHEMICAL_PREFIXES = frozenset({"mono", "di", "tri", "poly"})
_CONJUNCTION_WORDS = ("and/or", "and", "&")

_LEADING_LABEL_RE = re.compile(
    r"\s*(?:ingredients?|ingr[eé]dients?|zutaten|ingredientes)(?:\s+list)?\s*[:\-–]\s*", re.I
)
_LEADING_CONJ_RE = re.compile(r"(?:and/or|and|&)\s+", re.I)
_LESS_THAN_RE = re.compile(
    r"(?:and\s+)?(?:contains\s+)?(?:\d+(?:[.,]\d+)?\s*%\s+or\s+less|less\s+than\s+\d+(?:[.,]\d+)?\s*%)\s+of\s*"
    r"(?:the\s+following\s*)?:?\s*",
    re.I,
)
_STATEMENT_RE = re.compile(
    r"\b(?:may\s+(?:also\s+)?contain|allergy\s+(?:advice|information)|allergens?\s*:|traces?\s+of|"
    r"produced\s+in|manufactured\s+(?:in|on)|made\s+in\s+a|packed\s+in|processed\s+in|contains\s*:|"
    r"contains\s+(?!\d|less\b))",
    re.I,
)
_INCLUDING_RE = re.compile(r"(?:including|includes|incl\.?)\s*:?\s*", re.I)
_DETAIL_PREFIX_RE = re.compile(r"(?:from|contains?|source\s+of|made\s+from|of\s+which|with)\b\s*", re.I)
_PERCENT_ONLY_WORDS = frozenset({"min", "minimum", "max", "maximum", "approx", "approximately", "at", "least", "ca"})
_ABBREVIATIONS = frozenset({"incl", "approx", "min", "max", "ca", "vit", "etc", "eg", "ie", "sp", "spp", "var"})


@dataclass
class ParsedIngredient:
    raw: str
    normalized: str
    start: int
    end: int
    depth: int = 0
    percent: float | None = None
    e_number: str | None = None
    detail: str | None = None
    role: str = "leaf"  # leaf | group (compound ingredient) | class (functional label, e.g. "emulsifiers")
    children: list["ParsedIngredient"] = field(default_factory=list)
    path: str = ""
    conjunction: bool = False  # proposed "A and B" split; Layer 2 may collapse it back to one leaf


@dataclass
class ParseResult:
    source_text: str
    items: list[ParsedIngredient]
    statements: list[str]
    warnings: list[str]


def is_class_label(normalized: str, ctx: LocaleContext = ENGLISH) -> bool:
    english = ctx.class_label(normalized) or normalized
    return english in CLASS_LABELS or singularize_phrase(english) in CLASS_LABELS


def iter_nodes(items: list[ParsedIngredient], parent: ParsedIngredient | None = None):
    """Depth-first (node, parent) pairs in label order."""
    for node in items:
        yield node, parent
        yield from iter_nodes(node.children, node)


def iter_leaves(items: list[ParsedIngredient], parent: ParsedIngredient | None = None):
    for node in items:
        if node.children:
            yield from iter_leaves(node.children, node)
        else:
            yield node, parent


def assign_paths(items: list[ParsedIngredient], prefix: str = "") -> None:
    for i, node in enumerate(items):
        node.path = f"{prefix}{i}"
        assign_paths(node.children, f"{node.path}.")


def parse_ingredients(text: str, ctx: LocaleContext | None = None) -> ParseResult:
    ctx = ctx or ENGLISH
    if not isinstance(text, str):
        raise InputError("Ingredient text must be a string.")
    if len(text) > MAX_INPUT_CHARS:
        raise InputError(
            f"Ingredient text is too long ({len(text)} chars, limit {MAX_INPUT_CHARS}).",
            hint="Select only the ingredients section of the label.",
        )
    warnings: list[str] = []
    start, end = 0, len(text)
    label = _LEADING_LABEL_RE.match(text) or (ctx.label_re.match(text) if ctx.label_re else None)
    if label:
        start = label.end()

    statements: list[str] = []
    cut = _find_statement_cut(text, start, end, ctx)
    if cut is not None:
        for sentence in re.split(r"(?<=\.)\s+", text[cut:end].strip()):
            sentence = sentence.strip().rstrip(".").strip()
            if sentence:
                statements.append(sentence)
        end = cut

    items: list[ParsedIngredient] = []
    for s, e in _split(text, start, end, warnings):
        node = _parse_segment(text, s, e, 0, warnings, ctx)
        if node is not None:
            items.append(node)
    assign_paths(items)
    return ParseResult(source_text=text, items=items, statements=statements, warnings=warnings)


def _warn(warnings: list[str], message: str) -> None:
    if message not in warnings:
        warnings.append(message)


def _trim(text: str, s: int, e: int) -> tuple[int, int]:
    while s < e and (text[s].isspace() or text[s] in "-–•·"):
        s += 1
    while e > s and text[e - 1].isspace():
        e -= 1
    return s, e


def _depth_at(text: str, start: int, pos: int) -> int:
    depth = 0
    for ch in text[start:pos]:
        if ch in _OPEN:
            depth += 1
        elif ch in _CLOSE and depth > 0:
            depth -= 1
    return depth


def _find_statement_cut(text: str, start: int, end: int, ctx: LocaleContext) -> int | None:
    best = None
    for regex in (_STATEMENT_RE, ctx.statement_re):
        if regex is None:
            continue
        for m in regex.finditer(text, start, end):
            if _depth_at(text, start, m.start()) != 0:
                continue
            before = text[start:m.start()].rstrip()
            if not before or before[-1] in ".;,:":
                best = m.start() if best is None else min(best, m.start())
                break
    return best


def _is_sentence_dot(text: str, i: int, end: int) -> bool:
    if i + 1 < end and not text[i + 1].isspace():
        return False
    j = i
    while j > 0 and text[j - 1].isalpha():
        j -= 1
    word = text[j:i].lower()
    if len(word) == 1 or word in _ABBREVIATIONS:
        return False
    return True


def _split(text: str, s: int, e: int, warnings: list[str]) -> list[tuple[int, int]]:
    parts: list[tuple[int, int]] = []
    depth = 0
    seg = s
    for i in range(s, e):
        ch = text[i]
        if ch in _OPEN:
            depth += 1
        elif ch in _CLOSE:
            if depth > 0:
                depth -= 1
            else:
                _warn(warnings, f"Unbalanced closing '{ch}' at offset {i}.")
        elif depth == 0:
            if ch in ",;":
                if ch == "," and s < i < e - 1 and text[i - 1].isdigit() and text[i + 1].isdigit():
                    continue
                parts.append((seg, i))
                seg = i + 1
            elif ch == "." and _is_sentence_dot(text, i, e):
                parts.append((seg, i))
                seg = i + 1
    parts.append((seg, e))
    if depth > 0:
        _warn(warnings, f"Unclosed bracket near '{text[s:e][:40]}'; treated as closing at the end of the segment.")
    out = []
    for a, b in parts:
        a, b = _trim(text, a, b)
        if a < b:
            out.append((a, b))
    return out


def _find_top_level_char(text: str, s: int, e: int, char: str) -> int | None:
    depth = 0
    for i in range(s, e):
        ch = text[i]
        if ch in _OPEN:
            depth += 1
        elif ch in _CLOSE and depth > 0:
            depth -= 1
        elif ch == char and depth == 0:
            return i
    return None


def _top_level_groups(text: str, s: int, e: int) -> list[tuple[int, int]]:
    """Bracket groups at depth 0 as (open_index, close_index). Unclosed groups close at `e`."""
    groups: list[tuple[int, int]] = []
    depth = 0
    open_i = -1
    for i in range(s, e):
        ch = text[i]
        if ch in _OPEN:
            if depth == 0:
                open_i = i
            depth += 1
        elif ch in _CLOSE and depth > 0:
            depth -= 1
            if depth == 0:
                groups.append((open_i, i))
    if depth > 0:
        groups.append((open_i, e))
    return groups


def _parse_children(text: str, s: int, e: int, depth: int, warnings: list[str], ctx: LocaleContext) -> list[ParsedIngredient]:
    kids = []
    for a, b in _split(text, s, e, warnings):
        node = _parse_segment(text, a, b, depth, warnings, ctx)
        if node is not None:
            kids.append(node)
    return kids


def _conjunction_spans(text: str, s: int, e: int, normalized: str, ctx: LocaleContext) -> list[tuple[int, int]]:
    """Spans of the parts of "A and B [and C]" — or [] when the phrase must stay whole."""
    if is_class_label(normalized, ctx) or _PROTECTED_RE.search(normalized):
        return []
    words = _CONJUNCTION_WORDS + ctx.conjunctions
    pattern = re.compile(r"\s+(?:" + "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True)) + r")\s+", re.I)
    spans, prev = [], s
    for m in pattern.finditer(text, s, e):
        left = text[prev:m.start()]
        left_words = normalize_text(left).split()
        if left.rstrip().endswith("-") or (left_words and left_words[-1] in _CHEMICAL_PREFIXES):
            return []  # "mono- and diglycerides", "mono and diglycerides"
        spans.append((prev, m.start()))
        prev = m.end()
    if spans:
        spans.append((prev, e))
        trimmed = [_trim(text, a, b) for a, b in spans]
        return [(a, b) for a, b in trimmed if a < b]
    # Prefix-attached conjunctions (Hebrew "ו" in "סוכר ומלח"). Only
    # split when the right-hand word, minus the prefix, is a known
    # term — keeps compound terms like "חומרי טעם וריח" whole.
    return _prefix_conjunction_spans(text, s, e, ctx)


def _prefix_conjunction_spans(text: str, s: int, e: int, ctx: LocaleContext) -> list[tuple[int, int]]:
    prefixes = ctx.prefix_conjunctions
    if not prefixes:
        return []
    # Match `WHITESPACE<prefix><word_continuation>` — the prefix is
    # the first char after whitespace, and the word continues for at
    # least one more char so a bare `ו ` doesn't match.
    alt = "|".join(re.escape(p) for p in sorted(set(prefixes), key=len, reverse=True))
    pattern = re.compile(r"\s(" + alt + r")(\S+)")
    spans: list[tuple[int, int]] = []
    prev = s
    for m in pattern.finditer(text, s, e):
        prefix = m.group(1)
        rest = m.group(2)
        # Right-hand word normalised (strip any trailing punctuation).
        right_word = rest
        # Trim common trailing punctuation that parser produces mid-list.
        while right_word and right_word[-1] in ".,;:()[]":
            right_word = right_word[:-1]
        if not ctx.has_term(normalize_text(right_word)):
            continue
        # Left-hand word must also be a known term, otherwise we are
        # splitting mid-ingredient name (defensive).
        left_text = text[prev:m.start()]
        left_normalized = normalize_text(left_text).strip()
        if not left_normalized or not ctx.has_term(left_normalized.split()[-1] if left_normalized.split() else ""):
            continue
        spans.append((prev, m.start()))
        prev = m.start() + 1 + len(prefix)  # skip the leading space + prefix letter
    if not spans:
        return []
    spans.append((prev, e))
    trimmed = [_trim(text, a, b) for a, b in spans]
    return [(a, b) for a, b in trimmed if a < b]


def _parse_segment(text: str, s: int, e: int, depth: int, warnings: list[str], ctx: LocaleContext) -> ParsedIngredient | None:
    s, e = _trim(text, s, e)
    if s >= e:
        return None
    less = _LESS_THAN_RE.match(text, s, e)
    if less and less.end() > s:
        s, e = _trim(text, less.end(), e)
        if s >= e:
            return None
    lead = _LEADING_CONJ_RE.match(text, s, e)  # Oxford comma: "salt, pepper, and garlic"
    if lead:
        s, e = _trim(text, lead.end(), e)
        if s >= e:
            return None
    raw = text[s:e]

    colon = _find_top_level_char(text, s, e, ":")
    first_group = _top_level_groups(text, s, e)
    if colon is not None and (not first_group or colon < first_group[0][0]):
        label_raw = text[s:colon]
        label = normalize_text(label_raw)
        if label in INGREDIENT_LABELS or label in ctx.label_words:
            return _parse_segment(text, colon + 1, e, depth, warnings, ctx)
        kids = _parse_children(text, colon + 1, e, depth + 1, warnings, ctx)
        if kids:
            role = "class" if is_class_label(label, ctx) else "group"
            return ParsedIngredient(
                raw=raw, normalized=label, start=s, end=e, depth=depth,
                percent=parse_percent(label_raw), role=role, children=kids,
            )

    groups = first_group
    if groups:
        pieces, prev = [], s
        for o, c in groups:
            pieces.append(text[prev:o])
            prev = min(c + 1, e)
        pieces.append(text[prev:e])
        head_raw = " ".join(pieces)
    else:
        head_raw = raw

    e_prefixes = ctx.e_number_prefixes
    percent = parse_percent(head_raw)
    e_info = find_e_number(head_raw, e_prefixes)
    e_number = e_info[0] if e_info else None
    head_text = head_raw[: e_info[1]] + " " + head_raw[e_info[2]:] if e_info else head_raw
    normalized = normalize_text(head_text)
    class_head = is_class_label(normalized, ctx)

    children: list[ParsedIngredient] = []
    details: list[str] = []
    for o, c in groups:
        in_s, in_e = _trim(text, o + 1, c)
        if in_s >= in_e:
            continue
        inner = text[in_s:in_e]
        inner_norm = normalize_text(inner)
        if not [w for w in inner_norm.split() if w not in _PERCENT_ONLY_WORDS]:
            if percent is None:
                percent = parse_percent(inner)
            continue
        including = _INCLUDING_RE.match(inner)
        if including:
            children.extend(_parse_children(text, in_s + including.end(), in_e, depth + 1, warnings, ctx))
            continue
        parts = _split(text, in_s, in_e, warnings)
        nested = _find_top_level_char(text, in_s, in_e, ":") is not None or any(ch in _OPEN for ch in inner)
        if len(parts) > 1 or class_head or nested:
            children.extend(_parse_children(text, in_s, in_e, depth + 1, warnings, ctx))
            continue
        inner_e = find_e_number(inner, e_prefixes)
        if inner_e and not normalize_text(inner[: inner_e[1]] + " " + inner[inner_e[2]:]):
            if e_number is None:
                e_number = inner_e[0]
            continue
        prefix = _DETAIL_PREFIX_RE.match(inner)
        detail = normalize_text(inner[prefix.end():] if prefix else inner)
        if detail:
            details.append(detail)
        if percent is None:
            percent = parse_percent(inner)

    if not children and not groups:
        spans = _conjunction_spans(text, s, e, normalized, ctx)
        if spans:
            kids = [k for a, b in spans if (k := _parse_segment(text, a, b, depth + 1, warnings, ctx)) is not None]
            if len(kids) > 1:
                for kid in kids:
                    if percent is not None and kid.percent == percent:
                        kid.percent = None  # "salt and pepper 2%": the 2% belongs to the pair
                return ParsedIngredient(
                    raw=raw, normalized=normalized, start=s, end=e, depth=depth, percent=percent,
                    role="group", children=kids, conjunction=True,
                )

    if not normalized and e_number:
        normalized = e_number.lower()
    role = ("class" if class_head else "group") if children else "leaf"
    return ParsedIngredient(
        raw=raw, normalized=normalized, start=s, end=e, depth=depth, percent=percent,
        e_number=e_number, detail=" ".join(details) or None, role=role, children=children,
    )
