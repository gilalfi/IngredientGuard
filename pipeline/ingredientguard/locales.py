"""Label-language hook (Layer 1 extension point).

English rules are built into the parser and matcher. Additional label languages are plain JSON
tables in `ingredientguard/locale_tables/<code>.json` that map local wording onto the English
vocabulary the dataset already understands:

  terms              local ingredient name   -> English dataset alias   ("סוכר" -> "sugar")
  class_labels       local functional label  -> English class label     ("מתחלב" -> "emulsifier")
  label_prefixes     "Ingredients:" equivalents stripped from the start of the text
  statement_markers  allergen / "may contain" phrases that end the ingredient list
  qualifiers         marketing words removed as a fallback ("organic")
  conjunctions       standalone words that join two ingredients ("and")
  prefix_conjunctions  prefix letters that mean "and" when attached to a known
                     term (Hebrew "ו" in "סוכר ומלח" — split only if the right-
                     hand word minus the prefix is already in `terms` / `class_labels`,
                     so compound terms like "חומרי טעם וריח" stay whole)
  e_number_prefixes  extra spellings in front of E-number digits

Locales never change scoring. They only add lookup variants, so an English label produces
byte-identical results whether or not other locale tables are installed. `auto` enables a
locale only when its `detect` regex (usually a Unicode script range) matches the input.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import cached_property, lru_cache
from pathlib import Path

from .errors import InputError
from .normalize import normalize_text, strip_qualifiers

LOCALE_DIR = Path(__file__).resolve().parent / "locale_tables"
_CODE_RE = re.compile(r"^[a-z]{2,3}$")


@dataclass(frozen=True)
class Locale:
    code: str
    name: str
    detect: str | None = None
    label_prefixes: tuple[str, ...] = ()
    statement_markers: tuple[str, ...] = ()
    terms: dict[str, str] = field(default_factory=dict)
    class_labels: dict[str, str] = field(default_factory=dict)
    qualifiers: tuple[str, ...] = ()
    conjunctions: tuple[str, ...] = ()
    prefix_conjunctions: tuple[str, ...] = ()
    e_number_prefixes: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, data: dict, code: str) -> "Locale":
        def norm_map(value) -> dict[str, str]:
            if not isinstance(value, dict):
                return {}
            out = {}
            for k, v in value.items():
                key, target = normalize_text(str(k)), normalize_text(str(v))
                if key and target:
                    out[key] = target
            return out

        def str_tuple(value) -> tuple[str, ...]:
            return tuple(str(v).strip() for v in value if str(v).strip()) if isinstance(value, list) else ()

        return cls(
            code=code,
            name=str(data.get("name", code)),
            detect=data.get("detect") or None,
            label_prefixes=str_tuple(data.get("label_prefixes")),
            statement_markers=str_tuple(data.get("statement_markers")),
            terms=norm_map(data.get("terms")),
            class_labels=norm_map(data.get("class_labels")),
            qualifiers=tuple(normalize_text(q) for q in str_tuple(data.get("qualifiers"))),
            conjunctions=str_tuple(data.get("conjunctions")),
            prefix_conjunctions=str_tuple(data.get("prefix_conjunctions")),
            e_number_prefixes=str_tuple(data.get("e_number_prefixes")),
        )


@dataclass(frozen=True)
class LocaleContext:
    """The active set of extra locales for one analysis (empty = English only)."""

    locales: tuple[Locale, ...] = ()

    @property
    def codes(self) -> list[str]:
        return ["en"] + [loc.code for loc in self.locales]

    def canonical(self, normalized: str) -> str | None:
        """English alias for a local ingredient or class term, if any locale defines one."""
        for loc in self.locales:
            hit = loc.terms.get(normalized) or loc.class_labels.get(normalized)
            if hit:
                return hit
        return None

    def class_label(self, normalized: str) -> str | None:
        for loc in self.locales:
            hit = loc.class_labels.get(normalized)
            if hit:
                return hit
        return None

    def strip_qualifiers(self, normalized: str) -> str:
        out = strip_qualifiers(normalized)
        words = [w for w in out.split() if not any(w == q for loc in self.locales for q in loc.qualifiers)]
        return " ".join(words)

    @cached_property
    def label_re(self) -> re.Pattern | None:
        return _alternation([p for loc in self.locales for p in loc.label_prefixes], r"\s*(?:", r")\s*[:\-–]\s*")

    @cached_property
    def statement_re(self) -> re.Pattern | None:
        return _alternation([p for loc in self.locales for p in loc.statement_markers], r"(?<!\w)(?:", r")(?!\w)")

    @cached_property
    def label_words(self) -> frozenset[str]:
        return frozenset(normalize_text(p) for loc in self.locales for p in loc.label_prefixes)

    @property
    def conjunctions(self) -> tuple[str, ...]:
        return tuple(c for loc in self.locales for c in loc.conjunctions)

    @property
    def prefix_conjunctions(self) -> tuple[str, ...]:
        """Prefix letters that mean "and" when attached to a known term.
        Parser-side check that strips the prefix and consults `has_term`."""
        return tuple(dict.fromkeys(p for loc in self.locales for p in loc.prefix_conjunctions))

    def has_term(self, normalized: str) -> bool:
        """True when the normalised word is in any active locale's terms
        or class_labels. Used by the parser's prefix-conjunction split
        so a compound like "חומרי טעם וריח" stays whole (ריח isn't a
        known term) while "סוכר ומלח" splits (both parts are known)."""
        if not normalized:
            return False
        for loc in self.locales:
            if normalized in loc.terms or normalized in loc.class_labels:
                return True
        return False

    @property
    def e_number_prefixes(self) -> tuple[str, ...]:
        return tuple(sorted({p for loc in self.locales for p in loc.e_number_prefixes}))


ENGLISH = LocaleContext()


def _alternation(words: list[str], prefix: str, suffix: str) -> re.Pattern | None:
    if not words:
        return None
    alt = "|".join(re.escape(w) for w in sorted(set(words), key=len, reverse=True))
    return re.compile(prefix + alt + suffix, re.I)


def available_locales() -> list[str]:
    return sorted(p.stem for p in LOCALE_DIR.glob("*.json") if _CODE_RE.match(p.stem))


@lru_cache(maxsize=None)
def load_locale(code: str) -> Locale:
    code = code.strip().lower()
    if not _CODE_RE.match(code):
        raise InputError(f"Invalid locale code '{code}'.")
    path = LOCALE_DIR / f"{code}.json"
    if not path.is_file():
        raise InputError(f"Unknown label locale '{code}'.", hint=f"Available: en, {', '.join(available_locales())}.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise InputError(f"Locale table '{path.name}' is unreadable: {exc}") from exc
    return Locale.from_dict(data, code)


def resolve_locales(spec, text: str = "") -> LocaleContext:
    """`spec`: "auto" (default), "en", a code such as "he", a comma list "en,he", or a list."""
    if spec is None or spec == "" or spec == "auto":
        detected = []
        for code in available_locales():
            loc = load_locale(code)
            if loc.detect and re.search(loc.detect, text):
                detected.append(loc)
        return LocaleContext(tuple(detected))
    codes = spec if isinstance(spec, (list, tuple)) else str(spec).split(",")
    extra = [load_locale(c) for c in dict.fromkeys(c.strip().lower() for c in codes) if c and c != "en"]
    return LocaleContext(tuple(extra))
