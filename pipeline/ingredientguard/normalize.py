"""Layer 1 (part): text normalization primitives shared by the parser, matcher and dataset loader.

Everything that turns a string into a lookup key lives here, so dataset aliases and
label text are always normalized identically.
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

PERCENT_RE = re.compile(r"(?<![\w.])(\d{1,3}(?:[.,]\d+)?)\s*%")
_FOOTNOTE_RE = re.compile(r"[*†‡§¹²³⁰-⁹]")
_NON_WORD_RE = re.compile(r"[^\w\s]")
_SPACE_RE = re.compile(r"\s+")

# E-numbers (EU) and INS codes (Codex). Examples: E330, e 330, E-471, INS 330, E150d, E160a(ii).
DEFAULT_E_PREFIXES = ("E", "e", "INS", "ins")


@lru_cache(maxsize=32)
def e_number_regex(extra_prefixes: tuple[str, ...] = ()) -> re.Pattern:
    """E-number pattern; locales may add prefixes (see locales.py) without changing the default."""
    prefixes = sorted(set(DEFAULT_E_PREFIXES + tuple(extra_prefixes)), key=len, reverse=True)
    alternation = "|".join(re.escape(p) for p in prefixes)
    return re.compile(
        rf"(?<!\w)(?:{alternation})\s?-?\s?(\d{{3,4}})([a-jA-J])?(?:\s?\(\s?([ivxIVX]{{1,4}})\s?\))?(?!\w)"
    )


E_NUMBER_RE = e_number_regex()

SPELLING = {
    "colour": "color", "colours": "colors", "colouring": "coloring", "colourings": "colorings",
    "flavour": "flavor", "flavours": "flavors", "flavouring": "flavoring", "flavourings": "flavorings",
    "fibre": "fiber", "fibres": "fibers", "yoghurt": "yogurt", "yoghurts": "yogurts",
    "stabiliser": "stabilizer", "stabilisers": "stabilizers", "caramelised": "caramelized",
    "hydrolysed": "hydrolyzed", "pasteurised": "pasteurized", "homogenised": "homogenized",
    "iodised": "iodized", "sulphite": "sulfite", "sulphites": "sulfites", "sulphur": "sulfur",
    "sulphate": "sulfate", "aluminium": "aluminum", "alkalised": "alkalized",
    "wholegrain": "whole grain", "soya": "soy", "demineralised": "demineralized",
    "autolysed": "autolyzed", "caramelise": "caramelize",
}

# Marketing / preparation qualifiers that can be removed as a *fallback* lookup
# (the full phrase is always tried first, so "natural flavor" still matches itself).
QUALIFIERS = (
    "certified organic", "organic", "natural", "fresh", "free range", "non gmo", "gmo free",
    "fairtrade", "fair trade", "certified", "pure", "premium", "sustainably sourced", "unrefined",
    "cold pressed", "roasted", "toasted", "ground", "chopped", "sliced", "diced", "dried",
    "pasteurized", "homogenized", "concentrated", "reconstituted", "filtered", "raw",
    "for freshness", "to preserve freshness", "to maintain freshness", "added", "as a preservative",
)
_QUALIFIER_RE = re.compile(r"\b(?:" + "|".join(re.escape(q) for q in sorted(QUALIFIERS, key=len, reverse=True)) + r")\b")


def strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def normalize_text(text: str) -> str:
    """Canonical lookup key: lowercase, accent-free, US spelling, no punctuation/percentages."""
    s = strip_accents(text).lower()
    s = s.replace("’", "").replace("'", "")
    s = _FOOTNOTE_RE.sub(" ", s)
    s = PERCENT_RE.sub(" ", s)
    s = _NON_WORD_RE.sub(" ", s).replace("_", " ")
    words = []
    for word in s.split():
        words.append(SPELLING.get(word, word))
    return _SPACE_RE.sub(" ", " ".join(words)).strip()


def strip_qualifiers(normalized: str) -> str:
    return _SPACE_RE.sub(" ", _QUALIFIER_RE.sub(" ", normalized)).strip()


def singularize_word(word: str) -> str:
    if len(word) <= 3 or word.endswith(("ss", "us", "is", "sses")):
        return word
    if word.endswith("ies"):
        return word[:-3] + "y"
    if word.endswith(("oes", "ches", "shes", "xes")):
        return word[:-2]
    if word.endswith("s"):
        return word[:-1]
    return word


def singularize_phrase(normalized: str) -> str:
    words = normalized.split()
    if not words:
        return normalized
    words[-1] = singularize_word(words[-1])
    return " ".join(words)


def canonical_e_number(digits: str, letter: str | None = None, roman: str | None = None) -> str:
    code = f"E{int(digits)}"
    if letter:
        code += letter.lower()
    if roman:
        code += f"({roman.lower()})"
    return code


def find_e_number(text: str, extra_prefixes: tuple[str, ...] = ()) -> tuple[str, int, int] | None:
    """Return (canonical_code, start, end) of the first E-number/INS code in `text`."""
    m = e_number_regex(tuple(extra_prefixes)).search(text)
    if not m:
        return None
    return canonical_e_number(m.group(1), m.group(2), m.group(3)), m.start(), m.end()


def e_number_fallbacks(code: str) -> list[str]:
    """E160a(ii) -> [E160a(ii), E160a, E160]; used when the exact sub-code is not in the dataset."""
    out = [code]
    base = code.split("(", 1)[0]
    if base != code:
        out.append(base)
    stripped = base.rstrip("abcdefghij")
    if stripped != base:
        out.append(stripped)
    return out


def parse_percent(text: str) -> float | None:
    m = PERCENT_RE.search(text)
    if not m:
        return None
    value = float(m.group(1).replace(",", "."))
    if 0 < value <= 100:
        return value
    return None


def last_token(normalized: str) -> str:
    parts = normalized.split()
    return parts[-1] if parts else ""
