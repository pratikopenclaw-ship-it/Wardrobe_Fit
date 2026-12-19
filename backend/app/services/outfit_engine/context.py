"""Everything the engine needs to know about one request, loaded once."""

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.item import ClothingItem, ItemHistory
from app.models.outfit import Outfit, OutfitItem, OutfitStatus, UserFeedback
from app.models.preference import UserPreference
from app.models.user import User
from app.models.wardrobe import ColorRule, OccasionRule, RejectedCombination, ScoringWeight
from app.services.item_scorer import get_season
from app.services.outfit_engine.colors import ColorRules
from app.services.outfit_engine.personal import PersonalRules, load_personal
from app.services.weather_service import WeatherData
from app.utils.garment_vocabulary import ITEM_ROLE, OCCASION_FORMALITY
from app.utils.timezone import get_user_today
from app.utils.wardrobe_vocabulary import FORMALITY_LEVELS

# The pieces that make a combination. A belt or socks do not turn it into a new one.
CORE_ROLES = frozenset(
    {"full_body", "base_top", "mid_layer", "suit", "outer_layer", "bottom", "footwear"}
)
TOP_ROLES = frozenset({"base_top", "full_body"})

DEFAULT_WEIGHTS: dict[str, float] = {
    "weather": 25,
    "harmony": 25,
    "freshness": 20,
    "occasion": 10,
    "palette": 10,
    "body": 10,
    "outfit_repeat_days": 14,
    "shown_hold_hours": 12,
    "rejected_item_factor": 0.85,
    # Gap report and reuse list (spec §8 and §9)
    "min_harmony": 0.45,
    "coverage_min": 5,
    "reuse_min_outfits": 2,
    "reuse_idle_days": 120,
    "reuse_snooze_days": 90,
    # In-store check (spec §11)
    "duplicate_delta_e": 10,
    "check_min_outfits": 3,
    "wears_top": 30,
    "wears_bottom": 50,
    "wears_outerwear": 50,
    "wears_ethnic_top": 6,
    "wears_ethnic_bottom": 6,
    "wears_ethnic_set": 3,
    "wears_footwear": 80,
    "wears_accessory": 60,
    "wears_innerwear": 40,
    "wears_activewear": 40,
}


def role_of(item: ClothingItem) -> str | None:
    return ITEM_ROLE.get((item.type or "").lower())


def core_key(items: Iterable[ClothingItem]) -> frozenset[UUID]:
    return frozenset(item.id for item in items if role_of(item) in CORE_ROLES)


@dataclass(frozen=True)
class Occasion:
    key: str
    name: str
    formality_min: int
    formality_max: int
    allowed_categories: frozenset[str] = frozenset()  # empty allows every category
    preferred_categories: frozenset[str] = frozenset()
    excluded_types: frozenset[str] = frozenset()
    preferred_colors: frozenset[str] = frozenset()
    avoid_colors: frozenset[str] = frozenset()
    top_repeat_days: int = 0

    @classmethod
    def from_rule(cls, rule: OccasionRule) -> "Occasion":
        return cls(
            key=rule.key,
            name=rule.name,
            formality_min=rule.formality_min,
            formality_max=rule.formality_max,
            allowed_categories=frozenset(rule.allowed_categories),
            preferred_categories=frozenset(rule.preferred_categories),
            excluded_types=frozenset(rule.excluded_types),
            preferred_colors=frozenset(rule.preferred_color_families),
            avoid_colors=frozenset(rule.avoid_color_families),
            top_repeat_days=rule.top_repeat_days,
        )

    @classmethod
    def from_vocabulary(cls, key: str) -> "Occasion":
        """Upstream's occasions (travel, brunch, ...) have formality words but no rule."""
        words = OCCASION_FORMALITY.get(key, ("casual", "smart-casual"))
        levels = [FORMALITY_LEVELS[word] for word in words]
        return cls(key, key.replace("-", " ").capitalize(), min(levels), max(levels))


@dataclass
class EngineContext:
    occasion: Occasion
    weather: WeatherData
    target_date: date
    season: str
    preferences: UserPreference | None = None
    weights: dict[str, float] = field(default_factory=lambda: dict(DEFAULT_WEIGHTS))
    colors: ColorRules = field(default_factory=ColorRules)
    learned: dict = field(default_factory=dict)
    good_pairs: dict[UUID, list[UUID]] = field(default_factory=dict)
    # Days each item was worn or accepted for this occasion.
    item_days: dict[UUID, set[date]] = field(default_factory=dict)
    # Days each combination was worn or accepted, for any occasion.
    outfit_days: dict[frozenset[UUID], set[date]] = field(default_factory=dict)
    rejected: set[frozenset[UUID]] = field(default_factory=set)
    item_rejections: Counter[UUID] = field(default_factory=Counter)
    shown: set[frozenset[UUID]] = field(default_factory=set)
    personal: PersonalRules | None = None


async def load_occasion(db: AsyncSession, key: str) -> Occasion:
    rule = await db.get(OccasionRule, key)
    return Occasion.from_rule(rule) if rule else Occasion.from_vocabulary(key)


async def load_rules(db: AsyncSession) -> tuple[dict[str, float], ColorRules]:
    weights = DEFAULT_WEIGHTS | {
        row.key: row.value for row in (await db.scalars(select(ScoringWeight))).all()
    }
    return weights, ColorRules.build((await db.scalars(select(ColorRule))).all())


def _outfit_day(outfit: Outfit) -> date | None:
    """The day an outfit was worn or is meant for, or None when it was neither worn nor accepted."""
    feedback = outfit.feedback
    if feedback and feedback.actually_worn is False:
        return None
    if feedback and feedback.worn_at:
        return feedback.worn_at
    if outfit.status != OutfitStatus.accepted:
        return None
    return outfit.scheduled_for or (outfit.responded_at or outfit.created_at).date()


async def load_context(
    db: AsyncSession,
    user: User,
    occasion_key: str,
    weather: WeatherData,
    target_date: date | None = None,
    learned: dict | None = None,
    good_pairs: dict[UUID, list[UUID]] | None = None,
) -> EngineContext:
    target = target_date or get_user_today(user)
    occasion = await load_occasion(db, occasion_key)
    weights, colors = await load_rules(db)
    latitude = float(user.location_lat) if user.location_lat is not None else None
    context = EngineContext(
        occasion=occasion,
        weather=weather,
        target_date=target,
        season=get_season(target.month, latitude),
        preferences=user.preferences,
        weights=weights,
        colors=colors,
        learned=learned or {},
        good_pairs=good_pairs or {},
        personal=await load_personal(db, user.id),
    )

    days = max(int(weights["outfit_repeat_days"]), occasion.top_repeat_days)
    # One spare day, because created_at is in UTC and the rest in the user's timezone.
    since = target - timedelta(days=days + 1)
    shown_since = datetime.now(UTC) - timedelta(hours=weights["shown_hold_hours"])
    outfits = await db.scalars(
        select(Outfit)
        .outerjoin(UserFeedback, UserFeedback.outfit_id == Outfit.id)
        .where(
            Outfit.user_id == user.id,
            or_(
                UserFeedback.worn_at >= since,
                (Outfit.status == OutfitStatus.accepted)
                & or_(Outfit.scheduled_for >= since, Outfit.responded_at >= since),
                Outfit.created_at >= shown_since,
            ),
        )
        .options(
            selectinload(Outfit.items).selectinload(OutfitItem.item),
            selectinload(Outfit.feedback),
        )
    )
    item_days: defaultdict[UUID, set[date]] = defaultdict(set)
    outfit_days: defaultdict[frozenset[UUID], set[date]] = defaultdict(set)
    for outfit in outfits:
        items = [outfit_item.item for outfit_item in outfit.items]
        key = core_key(items)
        if outfit.created_at >= shown_since:
            context.shown.add(key)
        day = _outfit_day(outfit)
        if day is None:
            continue
        outfit_days[key].add(day)
        if outfit.occasion == occasion.key:
            for item in items:
                item_days[item.id].add(day)

    # Wears logged on a single item have no outfit, and maybe no occasion. Those count too.
    wears = await db.execute(
        select(ItemHistory.item_id, ItemHistory.worn_at)
        .join(ClothingItem, ClothingItem.id == ItemHistory.item_id)
        .where(
            ClothingItem.user_id == user.id,
            ItemHistory.worn_at >= since,
            or_(ItemHistory.occasion == occasion.key, ItemHistory.occasion.is_(None)),
        )
    )
    for item_id, worn_at in wears:
        item_days[item_id].add(worn_at)
    context.item_days = dict(item_days)
    context.outfit_days = dict(outfit_days)

    rejections = await db.scalars(
        select(RejectedCombination).where(RejectedCombination.user_id == user.id)
    )
    for rejection in rejections:
        context.rejected.add(frozenset(rejection.item_ids))
        if rejection.occasion == occasion.key:
            context.item_rejections.update(rejection.item_ids)
    return context
