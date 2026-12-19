"""Hard repeat rules (spec §5 step 4). Nothing in here is ever relaxed except `shown`."""

from datetime import date
from uuid import UUID

from app.models.item import ClothingItem
from app.services.outfit_engine.context import TOP_ROLES, EngineContext, role_of

# Why fewer outfits than asked for came out; the frontend has a text for each.
LIMIT_TOP = "top_repeat"
LIMIT_OUTFIT = "outfit_repeat"
LIMIT_REJECTED = "rejected"
LIMIT_SHOWN = "shown"
LIMIT_WARDROBE = "wardrobe"


def _within(days: set[date], target: date, limit: int) -> bool:
    # Both directions, because an outfit can already be accepted for tomorrow.
    return any(abs((target - day).days) < limit for day in days)


def top_is_blocked(item: ClothingItem, context: EngineContext) -> bool:
    limit = context.occasion.top_repeat_days
    return (
        limit > 0
        and role_of(item) in TOP_ROLES
        and _within(context.item_days.get(item.id, set()), context.target_date, limit)
    )


def blocked_by(key: frozenset[UUID], context: EngineContext) -> str | None:
    """The rule that forbids this combination, or None."""
    if key in context.rejected:
        return LIMIT_REJECTED
    repeat_days = int(context.weights["outfit_repeat_days"])
    if _within(context.outfit_days.get(key, set()), context.target_date, repeat_days):
        return LIMIT_OUTFIT
    return None
