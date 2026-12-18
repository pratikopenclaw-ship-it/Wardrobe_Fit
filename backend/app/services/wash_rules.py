"""FORK: wash limits, climate and wardrobe status (spec §7).

The status is always worked out again from the wear counter, the limit and "sent by hand", never
stepped from the previous one, so changing a rule or the region cannot leave an item stuck.
"""

from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal
from typing import NamedTuple
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.item import ClothingItem, WardrobeStatus
from app.models.wardrobe import ClimateProfile, WardrobeSettings, WashRule

DEFAULT_REGION = "DE"
FALLBACK_LIMIT = 3
FALLBACK_CARE = "machine"
LIFECYCLE_STATUSES = frozenset(
    {WardrobeStatus.retired, WardrobeStatus.reuse_candidate, WardrobeStatus.reused}
)
IN_BASKET = (WardrobeStatus.laundry.value, WardrobeStatus.dry_clean.value)


class WashTarget(NamedTuple):
    limit: int
    care: str


def climate_limit(limit: int, multiplier: Decimal) -> int:
    """The limit in this climate: rounded half up, at least 1. A limit of 0 stays "never"."""
    if limit <= 0:
        return 0
    return max(1, int((limit * multiplier).quantize(Decimal(1), rounding=ROUND_HALF_UP)))


class WashPolicy:
    """The wash rules and climate of one user, loaded once and applied to any number of items."""

    def __init__(self, rules: Iterable[WashRule], multiplier: Decimal):
        self._multiplier = multiplier
        self._by_category: dict[str, WashRule] = {}
        self._by_type: dict[tuple[str, str | None], WashRule] = {}
        for rule in rules:
            if rule.category:
                self._by_category[rule.category] = rule
            elif rule.type:
                self._by_type[(rule.type, rule.subtype)] = rule

    @classmethod
    async def load(cls, db: AsyncSession, user_id: UUID) -> "WashPolicy":
        rules = (await db.execute(select(WashRule))).scalars().all()
        region = await db.scalar(
            select(WardrobeSettings.region).where(WardrobeSettings.user_id == user_id)
        )
        multiplier = await db.scalar(
            select(ClimateProfile.multiplier).where(
                ClimateProfile.region == (region or DEFAULT_REGION)
            )
        )
        return cls(rules, multiplier if multiplier is not None else Decimal(1))

    def evaluate(
        self, item_type: str | None, subtype: str | None, category: str | None
    ) -> WashTarget:
        type_ = (item_type or "").lower()
        rule = (
            self._by_category.get(category or "")
            or self._by_type.get((type_, (subtype or "").strip().lower()))
            or self._by_type.get((type_, None))
        )
        if rule is None:
            return WashTarget(climate_limit(FALLBACK_LIMIT, self._multiplier), FALLBACK_CARE)
        return WashTarget(climate_limit(rule.wear_limit, self._multiplier), rule.care)

    def apply(self, item: ClothingItem) -> None:
        """Set the item's limit, care, status and needs_wash from its current values."""
        target = self.evaluate(item.type, item.subtype, item.category)
        limit = item.wash_interval if item.wash_interval is not None else target.limit
        care = item.care or target.care
        wears = item.wears_since_wash or 0
        due = bool(item.sent_to_laundry) or wears >= limit > 0

        item.wash_limit = limit
        item.effective_care = care
        # Upstream's suggestion filter and wash reminder read needs_wash.
        item.needs_wash = due
        if item.wardrobe_status in LIFECYCLE_STATUSES:
            return
        if due:
            status = WardrobeStatus.dry_clean if care == "dry_clean" else WardrobeStatus.laundry
        else:
            status = WardrobeStatus.worn if wears > 0 else WardrobeStatus.clean
        item.wardrobe_status = status.value


async def recalculate_items(db: AsyncSession, user_id: UUID | None = None) -> None:
    """Apply the current rules to every item of one user, or of everyone when a rule changed."""
    query = select(ClothingItem).with_for_update().execution_options(populate_existing=True)
    if user_id is not None:
        query = query.where(ClothingItem.user_id == user_id)
    await db.flush()
    policies: dict[UUID, WashPolicy] = {}
    for item in (await db.execute(query.order_by(ClothingItem.id))).scalars():
        if item.user_id not in policies:
            policies[item.user_id] = await WashPolicy.load(db, item.user_id)
        policies[item.user_id].apply(item)
    await db.flush()
