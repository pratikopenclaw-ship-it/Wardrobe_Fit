"""Score combinations and say why (spec §5 step 3)."""

from dataclasses import dataclass, field
from statistics import mean, median
from uuid import UUID

from app.models.item import ClothingItem
from app.services.item_scorer import (
    _preference_score,
    _recency_score,
    _resolve_temp_thresholds,
    _season_score,
    _usage_score,
    _weather_score,
    scoring_temp_range,
)
from app.services.outfit_engine.candidates import formality_gap, formality_level
from app.services.outfit_engine.colors import accents, family_of, harmony, is_patterned
from app.services.outfit_engine.combine import Combo, type_of
from app.services.outfit_engine.context import CORE_ROLES, TOP_ROLES, EngineContext, role_of
from app.utils.wardrobe_vocabulary import category_for

COMPONENTS = ("weather", "harmony", "freshness", "occasion", "palette", "body")

# Freshness looks back further than the hard repeat limits, so it can tell those items apart.
FRESH_AFTER_DAYS = 21
FORGOTTEN_AFTER_DAYS = 30
GAP_FACTOR = 0.8
FORMALITY_SPREAD_FACTOR = 0.75
PAIR_BONUS = 0.03
OCCASION_TAG_BONUS = 0.02

_WARMTH = {
    "coat": 3.0,
    "jacket": 2.0,
    "poncho": 1.5,
    "sweater": 1.5,
    "sweatshirt": 1.5,
    "hoodie": 1.5,
    "cardigan": 1.5,
    "blazer": 1.0,
    "suit": 1.0,
    "bandhgala": 1.0,
    "sherwani": 1.0,
    "nehru-jacket": 0.5,
    "vest": 0.5,
}
_WARM_MATERIALS = frozenset({"wool", "fleece", "down", "shearling"})
_DEGREES_PER_WARMTH = 5.0
_MAX_WARMTH = 4.5


@dataclass
class ScoredOutfit:
    items: Combo
    score: float
    parts: dict[str, float] = field(default_factory=dict)


def day_temperature(context: EngineContext) -> float:
    window = scoring_temp_range(context.weather)
    return sum(window) / 2 if window else context.weather.temperature


def _warmth(item: ClothingItem) -> float:
    base = _WARMTH.get(type_of(item), 0.0)
    return base + 0.5 if base and item.material in _WARM_MATERIALS else base


class Scorer:
    """Scores any number of outfits for one request. Per-item values are worked out once."""

    def __init__(self, context: EngineContext, wardrobe: list[ClothingItem]):
        self.context = context
        counts = [item.wear_count or 0 for item in wardrobe]
        self._median_wear = median(counts) if counts else 0
        self._items: dict[UUID, tuple[float, float, float]] = {}
        _, hot = _resolve_temp_thresholds(context.preferences)
        missing = (hot - 4 - day_temperature(context)) / _DEGREES_PER_WARMTH
        self._needed_warmth = min(max(missing, 0.0), _MAX_WARMTH)

    def _item(self, item: ClothingItem) -> tuple[float, float, float]:
        """(weather, freshness, adjustment) of one item."""
        known = self._items.get(item.id)
        if known is None:
            known = self._items[item.id] = self._score_item(item)
        return known

    def _score_item(self, item: ClothingItem) -> tuple[float, float, float]:
        context = self.context
        preferences = context.preferences
        weather = _weather_score(item, context.weather, preferences) * _season_score(
            item, context.season, context.weather, preferences
        )
        worn = {item.id: item.last_worn_at} if item.last_worn_at else {}
        freshness = _recency_score(
            item, context.target_date, FRESH_AFTER_DAYS, worn
        ) * _usage_score(item, self._median_wear)
        adjustment = _preference_score(item, preferences, context.learned)
        adjustment *= GAP_FACTOR ** formality_gap(item, context.occasion)
        rejections = context.item_rejections.get(item.id, 0)
        adjustment *= max(context.weights["rejected_item_factor"] ** rejections, 0.4)
        if context.occasion.key in (item.occasions or []):
            adjustment += OCCASION_TAG_BONUS
        return weather, min(freshness, 1.0), adjustment

    def rank(self, item: ClothingItem) -> float:
        """How good one item is on its own, to pick the best few per slot."""
        weather, freshness, adjustment = self._item(item)
        colour = self._occasion_colour([item])
        return weather * freshness * adjustment * (1.0 if colour is None else 0.5 + colour / 2)

    def _occasion_colour(self, items: list[ClothingItem]) -> float | None:
        occasion = self.context.occasion
        scores = []
        families = [family_of(item) for item in items]
        if occasion.preferred_colors:
            scores.append(sum(f in occasion.preferred_colors for f in families) / len(items))
        if occasion.avoid_colors:
            scores.append(1 - sum(f in occasion.avoid_colors for f in families) / len(items))
        if occasion.preferred_categories:
            scores.append(
                sum(
                    (item.category or category_for(item.type)) in occasion.preferred_categories
                    for item in items
                )
                / len(items)
            )
        return mean(scores) if scores else None

    def _warmth_score(self, items: list[ClothingItem]) -> float:
        gap = sum(map(_warmth, items)) - self._needed_warmth
        # Being too cold is worse than having a layer to take off.
        return max(0.0, 1 - (gap / 4 if gap > 0 else -gap / 3))

    def score(self, items: Combo) -> ScoredOutfit:
        context = self.context
        core = [item for item in items if role_of(item) in CORE_ROLES] or list(items)
        clothes = [item for item in core if role_of(item) != "footwear"] or core
        values = [self._item(item) for item in core]
        top_weight = [2 if role_of(item) in TOP_ROLES else 1 for item in core]
        parts: dict[str, float | None] = {
            "weather": (mean(v[0] for v in values) + self._warmth_score(core)) / 2,
            "harmony": harmony(core, context.colors),
            "freshness": sum(v[1] * w for v, w in zip(values, top_weight, strict=True))
            / sum(top_weight),
            "occasion": self._occasion_colour(clothes),
            "palette": context.personal.palette(clothes) if context.personal else None,
            "body": context.personal.body(clothes) if context.personal else None,
        }
        known = {
            name: value
            for name, value in parts.items()
            if value is not None and context.weights[name] > 0
        }
        total_weight = sum(context.weights[name] for name in known) or 1
        total = sum(context.weights[name] * value for name, value in known.items()) / total_weight

        total *= mean(v[2] for v in values)
        levels = [level for item in core if (level := formality_level(item))]
        if levels and max(levels) - min(levels) >= 2:
            total *= FORMALITY_SPREAD_FACTOR
        ids = {item.id for item in core}
        pairs = sum(len(ids.intersection(context.good_pairs.get(i, ()))) for i in ids) // 2
        return ScoredOutfit(items, total + min(pairs, 3) * PAIR_BONUS, known)

    def explain(self, outfit: ScoredOutfit) -> list[str]:
        """Up to three plain sentences, built only from what the rules looked at."""
        context = self.context
        core = [item for item in outfit.items if role_of(item) in CORE_ROLES]
        clothes = [item for item in core if role_of(item) != "footwear"]
        reasons = []

        families = list(dict.fromkeys(f for item in clothes if (f := family_of(item))))
        preferred = [f for f in families if f in context.occasion.preferred_colors]
        if preferred:
            reasons.append(
                f"{_join(preferred).capitalize()} "
                f"{'is' if len(preferred) == 1 else 'are'} right for {context.occasion.name}."
            )
        strong = accents(core, context.colors)
        if outfit.parts["harmony"] >= 0.8:
            if not strong:
                reasons.append("The neutral colours work together without effort.")
            elif len(strong) == 1:
                reasons.append(f"A neutral base lets the {_colour(strong[0])} stand out.")
            else:
                reasons.append(f"{_join(strong).capitalize()} go well together.")
        elif sum(map(is_patterned, core)) == 1 and len(strong) <= 1:
            reasons.append("Only one piece has a pattern, so nothing competes.")

        warmest = max(clothes, key=_warmth, default=None)
        temperature = round(day_temperature(context))
        if warmest is not None and _warmth(warmest) and self._needed_warmth >= 1:
            reasons.append(f"The {_noun(warmest)} suits {temperature} °C.")
        elif self._needed_warmth == 0:
            reasons.append(f"Light enough for {temperature} °C.")

        def idle_days(item: ClothingItem) -> int:
            return (context.target_date - item.last_worn_at).days if item.last_worn_at else -1

        forgotten = max(clothes, key=idle_days, default=None)
        if forgotten is not None and idle_days(forgotten) >= FORGOTTEN_AFTER_DAYS:
            reasons.append(
                f"You haven't worn the {describe(forgotten)} for {idle_days(forgotten)} days."
            )
        return reasons[:3] or ["The best match among your clean clothes."]


def _colour(family: str) -> str:
    return family.replace("-", " ")


def _join(words: list[str]) -> str:
    words = [_colour(word) for word in words]
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def _noun(item: ClothingItem) -> str:
    kind = type_of(item)
    if kind == "pants":
        return (item.subtype or "trousers").replace("-", " ").lower()
    return kind.replace("-", " ")


def describe(item: ClothingItem) -> str:
    """`navy chinos`, `light blue shirt`."""
    family = family_of(item)
    return f"{_colour(family)} {_noun(item)}" if family else _noun(item)


def headline(items: Combo) -> str:
    main = [item for item in items if role_of(item) in CORE_ROLES and role_of(item) != "footwear"]
    # Top first, also after a swap changed the order.
    main.sort(key=lambda item: {"bottom": 1, "outer_layer": 2}.get(role_of(item), 0))
    names = [describe(item) for item in main[:2]]
    return " with ".join(names)[:1].upper() + " with ".join(names)[1:]
