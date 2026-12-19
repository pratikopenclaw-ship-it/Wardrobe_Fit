"""Colour maths and colour harmony. No database, no AI."""

from collections.abc import Iterable
from dataclasses import dataclass, field
from math import dist

from app.models.item import ClothingItem

Lab = tuple[float, float, float]

# Denim in these colours behaves like a neutral, whatever its colour family says.
_DENIM_NEUTRALS = frozenset({"blue", "light-blue", "navy", "black", "gray"})
_QUIET_PATTERNS = frozenset({None, "", "solid", "textured"})

SCORE_ONE_ACCENT = 1.0
SCORE_NEUTRALS = 0.85
SCORE_ONE_COLOUR = 0.7
SCORE_PAIRED = 0.85
SCORE_UNRELATED = 0.5
SCORE_CLASH = 0.2
_PATTERN_FACTOR = {0: 1.0, 1: 1.0, 2: 0.55}
_MANY_PATTERNS_FACTOR = 0.35


def hex_to_lab(value: str) -> Lab:
    """CIE Lab (D65) of an sRGB hex colour such as `#1b2a4a`."""
    digits = value.lstrip("#")
    rgb = [int(digits[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    r, g, b = (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb)
    x = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047
    y = 0.2126729 * r + 0.7151522 * g + 0.0721750 * b
    z = (0.0193339 * r + 0.1191920 * g + 0.9503041 * b) / 1.08883
    fx, fy, fz = (
        t ** (1 / 3) if t > 216 / 24389 else (24389 / 27 * t + 16) / 116 for t in (x, y, z)
    )
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)


def delta_e(first: str, second: str) -> float:
    """Distance of two hex colours in Lab. Below 10 they look alike."""
    return dist(hex_to_lab(first), hex_to_lab(second))


@dataclass(frozen=True)
class ColorRules:
    neutrals: frozenset[str] = frozenset()
    goes_with: frozenset[frozenset[str]] = frozenset()
    clashes: frozenset[frozenset[str]] = frozenset()
    _cache: dict = field(default_factory=dict, compare=False, repr=False)

    @classmethod
    def build(cls, rules: Iterable) -> "ColorRules":
        rules = list(rules)
        return cls(
            neutrals=frozenset(r.family for r in rules if r.is_neutral),
            goes_with=frozenset(frozenset({r.family, o}) for r in rules for o in r.goes_with),
            clashes=frozenset(frozenset({r.family, o}) for r in rules for o in r.clashes_with),
        )


def family_of(item: ClothingItem) -> str | None:
    return (item.primary_color or (item.colors or [None])[0] or "").lower() or None


def is_neutral(item: ClothingItem, rules: ColorRules) -> bool:
    family = family_of(item)
    return family in rules.neutrals or (
        (item.type or "").lower() == "jeans" and family in _DENIM_NEUTRALS
    )


def accents(items: Iterable[ClothingItem], rules: ColorRules) -> list[str]:
    """The distinct non-neutral colour families, in order."""
    families = (family_of(i) for i in items if not is_neutral(i, rules))
    return list(dict.fromkeys(f for f in families if f))


def is_patterned(item: ClothingItem) -> bool:
    return item.pattern not in _QUIET_PATTERNS


def _accent_score(families: tuple[str, ...], neutrals: frozenset[str], rules: ColorRules) -> float:
    if not families:
        return SCORE_NEUTRALS if len(neutrals) != 1 else SCORE_ONE_COLOUR
    if len(families) == 1:
        return SCORE_ONE_ACCENT
    pairs = [frozenset({a, b}) for i, a in enumerate(families) for b in families[i + 1 :]]
    scores = [
        SCORE_CLASH
        if pair in rules.clashes
        else SCORE_PAIRED
        if pair in rules.goes_with
        else SCORE_UNRELATED
        for pair in pairs
    ]
    # One bad pair spoils the outfit, and every accent beyond the second adds noise.
    return min(scores) * 0.8 ** (len(families) - 2)


def harmony(items: list[ClothingItem], rules: ColorRules) -> float:
    """0 to 1: a neutral base with one accent is best; clashing colours and patterns are worst."""
    families = tuple(sorted(accents(items, rules)))
    neutrals = frozenset(f for i in items if is_neutral(i, rules) and (f := family_of(i)))
    key = (families, neutrals)
    score = rules._cache.get(key)
    if score is None:
        score = rules._cache[key] = _accent_score(families, neutrals, rules)
    return score * _PATTERN_FACTOR.get(sum(map(is_patterned, items)), _MANY_PATTERNS_FACTOR)
