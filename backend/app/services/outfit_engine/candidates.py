"""Which items may be used at all (spec §5 step 1)."""

from app.models.item import ClothingItem
from app.services.item_scorer import _weather_score
from app.services.outfit_engine.context import EngineContext, Occasion, role_of
from app.utils.wardrobe_vocabulary import FORMALITY_LEVELS, category_for

# Shorts in the snow or a wool coat in a heatwave score 0.05.
WRONG_FOR_WEATHER = 0.1
# A wardrobe seldom has a formal version of everything, so when none of these fits the occasion,
# items one level off are allowed in, at a lower score.
_STRETCHABLE_ROLES = frozenset({"base_top", "bottom", "outer_layer", "mid_layer", "footwear"})
# Dress codes do not apply to these.
_ANY_FORMALITY = frozenset({"accessory", "innerwear"})


def formality_level(item: ClothingItem) -> int | None:
    return FORMALITY_LEVELS.get((item.formality or "").lower())


def formality_gap(item: ClothingItem, occasion: Occasion) -> int:
    """How many levels the item is outside the occasion's range. Unknown counts as fitting."""
    level = formality_level(item)
    category = item.category or category_for(item.type)
    if level is None or category in _ANY_FORMALITY or occasion.key in (item.occasions or []):
        return 0
    return max(occasion.formality_min - level, level - occasion.formality_max, 0)


def _category_fits(item: ClothingItem, occasion: Occasion) -> bool:
    category = item.category or category_for(item.type)
    return (item.type or "").lower() not in occasion.excluded_types and (
        not occasion.allowed_categories or category in occasion.allowed_categories
    )


def eligible_items(items: list[ClothingItem], context: EngineContext) -> list[ClothingItem]:
    usable = [
        item
        for item in items
        if _category_fits(item, context.occasion)
        and _weather_score(item, context.weather, context.preferences) > WRONG_FOR_WEATHER
    ]
    fitting = [item for item in usable if formality_gap(item, context.occasion) == 0]
    covered = {role_of(item) for item in fitting}
    stretched = [
        item
        for item in usable
        if formality_gap(item, context.occasion) == 1
        and role_of(item) in _STRETCHABLE_ROLES - covered
    ]
    return fitting + stretched
