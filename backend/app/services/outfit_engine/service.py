"""The engine's entry points: suggest outfits, swap one item, remember and forget rejections."""

import logging
from collections.abc import Iterable
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.item import ClothingItem, ItemStatus
from app.models.outfit import Outfit, OutfitItem, OutfitSource
from app.models.user import User
from app.models.wardrobe import RejectedCombination
from app.services.outfit_engine.candidates import eligible_items
from app.services.outfit_engine.combine import (
    Combo,
    build_combinations,
    goes_together,
    pick_accessory,
)
from app.services.outfit_engine.context import (
    CORE_ROLES,
    EngineContext,
    core_key,
    load_context,
    role_of,
)
from app.services.outfit_engine.rerank import rerank
from app.services.outfit_engine.rules import (
    LIMIT_SHOWN,
    LIMIT_TOP,
    LIMIT_WARDROBE,
    blocked_by,
    top_is_blocked,
)
from app.services.outfit_engine.score import ScoredOutfit, Scorer, headline
from app.services.weather_service import WeatherData
from app.utils.clothing import canonical_item_order, deduplicate_by_body_slot
from app.utils.errors import CodedValueError

logger = logging.getLogger(__name__)

RERANK_COUNT = 5


class NoOutfitLeftError(CodedValueError):
    """There are clothes, but the repeat rules or the occasion leave no outfit."""

    code = "NO_OUTFIT_LEFT"


class NoSwapLeftError(CodedValueError):
    code = "NO_SWAP_LEFT"


def find_outfits(
    items: list[ClothingItem], context: EngineContext, include: list[ClothingItem] | None = None
) -> tuple[list[ScoredOutfit], list[str]]:
    """Every allowed outfit, best first, and the rules that took some away."""
    include = include or []
    included = {item.id for item in include}
    scorer = Scorer(context, items)
    eligible = eligible_items(items, context)
    open_items = [i for i in eligible if i.id in included or not top_is_blocked(i, context)]
    limits = {LIMIT_TOP} if len(open_items) < len(eligible) else set()

    fresh: list[ScoredOutfit] = []
    shown: list[ScoredOutfit] = []
    for combo in build_combinations(open_items, context, scorer.rank, include):
        key = core_key(combo)
        reason = blocked_by(key, context)
        if reason:
            limits.add(reason)
            continue
        (shown if key in context.shown else fresh).append(scorer.score(combo))
    fresh.sort(key=lambda outfit: outfit.score, reverse=True)
    shown.sort(key=lambda outfit: outfit.score, reverse=True)
    # Outfits already shown today come last: new ones first, but never an empty page.
    if fresh and shown:
        limits.add(LIMIT_SHOWN)
    return fresh or shown, sorted(limits)


def pick_varied(outfits: list[ScoredOutfit], count: int) -> list[ScoredOutfit]:
    """The best outfits that differ in their main piece, then in the bottom, then any."""

    def piece(outfit: ScoredOutfit, *roles: str) -> UUID | None:
        return next((i.id for i in outfit.items if role_of(i) in roles), None)

    def top(outfit: ScoredOutfit):
        return piece(outfit, "full_body", "suit") or piece(outfit, "base_top", "mid_layer")

    picked: list[ScoredOutfit] = []
    differs = (
        lambda o: top(o) not in {top(p) for p in picked},
        lambda o: (
            (top(o), piece(o, "bottom")) not in {(top(p), piece(p, "bottom")) for p in picked}
        ),
        lambda o: True,
    )
    for is_different in differs:
        for outfit in outfits:
            if len(picked) == count:
                return picked
            if outfit not in picked and is_different(outfit):
                picked.append(outfit)
    return picked


def _complete(
    outfit: ScoredOutfit,
    items: list[ClothingItem],
    context: EngineContext,
    scorer: Scorer,
    include: Iterable[ClothingItem] = (),
) -> ScoredOutfit:
    """Adds the chosen extras, or one fitting accessory when there are none."""
    present = {item.id for item in outfit.items}
    extras = [item for item in include if item.id not in present]
    if not extras:
        accessory = pick_accessory(
            outfit.items, items, context, lambda combo: scorer.score(combo).score
        )
        extras = [accessory] if accessory else []
    return ScoredOutfit((*outfit.items, *extras), outfit.score, outfit.parts)


def _outfit_data(
    outfit: ScoredOutfit,
    reasons: list[str],
    engine: str,
    limits: list[str],
    why: str | None = None,
    model: str | None = None,
) -> dict:
    data = {
        "headline": headline(outfit.items),
        "highlights": [why, *reasons[:2]] if why else reasons,
        "_engine": engine,
        "_limits": limits,
        "_score": round(outfit.score, 3),
        "_parts": {name: round(value, 3) for name, value in outfit.parts.items()},
    }
    return data | ({"_ai_model": model} if model else {})


async def _forced_items(
    db: AsyncSession, user: User, include: list[UUID], items: list[ClothingItem]
) -> list[ClothingItem]:
    """The chosen items, even when they are dirty or would not be eligible."""
    known = {item.id: item for item in items}
    missing = [item_id for item_id in include if item_id not in known]
    if missing:
        rows = await db.scalars(
            select(ClothingItem).where(
                ClothingItem.id.in_(missing),
                ClothingItem.user_id == user.id,
                ClothingItem.status == ItemStatus.ready,
                ClothingItem.is_archived.is_(False),
            )
        )
        known |= {item.id: item for item in rows}
    if any(item_id not in known for item_id in include):
        raise CodedValueError(
            "One or more selected items could not be found or are not ready.",
            code="ITEMS_NOT_FOUND",
        )
    types = {item_id: (known[item_id].type or "").lower() for item_id in include}
    kept = deduplicate_by_body_slot(list(include), types, mandatory_item_ids=set(include))
    return [known[item_id] for item_id in kept]


async def suggest(
    recommender,
    user: User,
    occasion: str,
    weather: WeatherData,
    exclude_items: list[UUID] | None = None,
    include_items: list[UUID] | None = None,
    source: OutfitSource = OutfitSource.on_demand,
    count: int = 1,
    target_date: date | None = None,
) -> list[Outfit]:
    """Build, score, filter, optionally re-rank and save `count` outfits.

    `recommender` is upstream's RecommendationService: its item query and save are reused.
    """
    from app.services.recommendation_service import InsufficientWardrobeError

    db = recommender.db
    items = await recommender.get_candidate_items(
        user=user,
        weather=weather,
        occasion=occasion,
        preferences=user.preferences,
        exclude_items=exclude_items or [],
    )
    include = await _forced_items(db, user, include_items or [], items)
    if len({item.id for item in [*items, *include]}) < 2:
        raise InsufficientWardrobeError(
            "Not enough clean items in the wardrobe for an outfit. Add more or do the laundry."
        )
    context = await load_context(
        db,
        user,
        occasion,
        weather,
        target_date,
        learned=await recommender._get_learned_preferences(user.id, occasion=occasion),
        good_pairs=await recommender._get_good_item_pairs(user.id),
    )
    found, limits = find_outfits(items, context, include)
    if not found:
        if include:
            raise CodedValueError(
                "The selected items cannot make a complete outfit with the rest of your wardrobe.",
                code="SELECTED_ITEMS_INCOMPLETE",
            )
        if limits:
            raise NoOutfitLeftError("Every outfit for this occasion was worn recently or rejected.")
        raise InsufficientWardrobeError(
            "No clean clothes make a complete outfit for this occasion and weather."
        )

    best = pick_varied(found, max(count, RERANK_COUNT))
    ranked = await rerank(best, context, user)
    scorer = Scorer(context, items)
    eligible = eligible_items(items, context)
    short = (limits or [LIMIT_WARDROBE]) if len(ranked.outfits) < count else []
    types = {item.id: (item.type or "").lower() for item in [*items, *include]}

    saved = []
    for position, outfit in enumerate(ranked.outfits[:count]):
        full = _complete(outfit, eligible, context, scorer, include)
        saved.append(
            await recommender._save_outfit(
                _outfit_data(
                    full,
                    scorer.explain(outfit),
                    ranked.engine,
                    short,
                    ranked.why.get(position),
                    ranked.model,
                ),
                [item.id for item in full.items],
                types,
                user,
                weather,
                occasion,
                source,
                target_date,
            )
        )
    return saved


def _stored_weather(data: dict | None) -> WeatherData:
    if not data:
        raise NoSwapLeftError("This outfit has no weather to match a replacement to.")
    return WeatherData(**(data | {"timestamp": datetime.fromisoformat(data["timestamp"])}))


def _same_place(first: ClothingItem, second: ClothingItem) -> bool:
    """Whether two items dress the same place, so one can stand in for the other."""
    upper = {"base_top", "mid_layer"}
    a, b = role_of(first), role_of(second)
    if a == "accessory":
        return first.type == second.type
    return a == b or {a, b} <= upper


async def swap(
    recommender, user: User, outfit: Outfit, item_id: UUID, exclude: list[UUID]
) -> Outfit:
    """Replace one item of a waiting outfit with the next best fit. Not a rejection."""
    db = recommender.db
    old = next((oi.item for oi in outfit.items if oi.item_id == item_id), None)
    if old is None:
        raise CodedValueError("This item is not part of the outfit.", code="ITEMS_NOT_FOUND")
    rest: Combo = tuple(oi.item for oi in outfit.items if oi.item_id != item_id)
    weather = _stored_weather(outfit.weather_data)
    items = await recommender.get_candidate_items(
        user=user,
        weather=weather,
        occasion=outfit.occasion,
        preferences=user.preferences,
        exclude_items=[item_id, *exclude],
    )
    context = await load_context(db, user, outfit.occasion, weather, outfit.scheduled_for)
    scorer = Scorer(context, items)
    present = {item.id for item in rest}
    options = []
    for item in eligible_items(items, context):
        if item.id in present or not _same_place(old, item) or top_is_blocked(item, context):
            continue
        combo = (*rest, item)
        core = tuple(i for i in combo if role_of(i) in CORE_ROLES)
        is_core = role_of(old) in CORE_ROLES
        if is_core and (not goes_together(core) or blocked_by(core_key(combo), context)):
            continue
        options.append(scorer.score(combo))
    if not options:
        raise NoSwapLeftError("Nothing else in your wardrobe fits here.")

    best = max(options, key=lambda option: option.score)
    limits = (outfit.ai_raw_response or {}).get("_limits", [])
    data = _outfit_data(best, scorer.explain(best), "rules", limits)
    types = {item.id: (item.type or "").lower() for item in best.items}
    await db.execute(delete(OutfitItem).where(OutfitItem.outfit_id == outfit.id))
    for position, new_id in enumerate(canonical_item_order(list(types), types)):
        db.add(OutfitItem(outfit_id=outfit.id, item_id=new_id, position=position))
    outfit.ai_raw_response = data
    outfit.reasoning = data["headline"]
    outfit.style_notes = None
    await db.commit()
    return outfit


async def record_rejection(db: AsyncSession, outfit: Outfit) -> None:
    """Never suggest this combination again. The caller commits."""
    key = core_key(outfit_item.item for outfit_item in outfit.items)
    if not key:
        return
    row = insert(RejectedCombination).values(
        outfit_id=outfit.id,
        user_id=outfit.user_id,
        item_ids=sorted(key),
        occasion=outfit.occasion,
    )
    await db.execute(
        row.on_conflict_do_update(
            index_elements=["outfit_id"], set_={"item_ids": row.excluded.item_ids}
        )
    )


async def forget_rejection(db: AsyncSession, outfit: Outfit) -> None:
    """Undo `record_rejection`. The caller commits."""
    await db.execute(delete(RejectedCombination).where(RejectedCombination.outfit_id == outfit.id))
