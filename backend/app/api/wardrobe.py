"""FORK: occasions, wash rules, region and the laundry basket (spec §4 and §7)."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.database import DbSession
from app.models.item import ClothingItem
from app.models.user import User
from app.models.wardrobe import ClimateProfile, OccasionRule, WardrobeSettings, WashRule
from app.schemas.item import ItemResponse
from app.schemas.wardrobe import (
    ClimateResponse,
    LaundryResponse,
    LaundryResult,
    LaundrySendRequest,
    LaundryWashRequest,
    OccasionResponse,
    OccasionUpdate,
    WardrobeSettingsResponse,
    WardrobeSettingsUpdate,
    WashRuleResponse,
    WashRuleUpdate,
)
from app.services.item_service import ItemService
from app.services.wash_rules import (
    DEFAULT_REGION,
    IN_BASKET,
    LIFECYCLE_STATUSES,
    WashPolicy,
    recalculate_items,
)
from app.utils.auth import get_current_user
from app.utils.errors import CodedHTTPException
from app.utils.timezone import get_user_today

router = APIRouter(tags=["wardrobe"])
CurrentUser = Annotated[User, Depends(get_current_user)]


@router.get("/occasions", response_model=list[OccasionResponse])
async def list_occasions(db: DbSession, current_user: CurrentUser) -> list[OccasionRule]:
    return list((await db.scalars(select(OccasionRule).order_by(OccasionRule.position))).all())


@router.patch("/occasions/{key}", response_model=OccasionResponse)
async def update_occasion(
    key: str, request: OccasionUpdate, db: DbSession, current_user: CurrentUser
) -> OccasionRule:
    occasion = await db.get(OccasionRule, key, with_for_update=True)
    if occasion is None:
        raise CodedHTTPException(
            status.HTTP_404_NOT_FOUND, "OCCASION_NOT_FOUND", "Occasion not found"
        )
    for field, value in request.model_dump(exclude_unset=True).items():
        # Only the note can be cleared; a null for any other field means "no change".
        if value is not None or field == "notes":
            setattr(occasion, field, value)
    if occasion.formality_min > occasion.formality_max:
        raise CodedHTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "INVALID_FORMALITY_RANGE",
            "The lowest formality must not be above the highest",
        )
    await db.flush()
    return occasion


@router.get("/wash-rules", response_model=list[WashRuleResponse])
async def list_wash_rules(db: DbSession, current_user: CurrentUser) -> list[WashRule]:
    return list((await db.scalars(select(WashRule).order_by(WashRule.id))).all())


@router.patch("/wash-rules/{rule_id}", response_model=WashRuleResponse)
async def update_wash_rule(
    rule_id: int, request: WashRuleUpdate, db: DbSession, current_user: CurrentUser
) -> WashRule:
    rule = await db.get(WashRule, rule_id, with_for_update=True)
    if rule is None:
        raise CodedHTTPException(
            status.HTTP_404_NOT_FOUND, "WASH_RULE_NOT_FOUND", "Wash rule not found"
        )
    for field, value in request.model_dump(exclude_none=True).items():
        setattr(rule, field, value)
    await recalculate_items(db)
    return rule


async def _settings_response(db: DbSession, user_id: UUID) -> WardrobeSettingsResponse:
    settings = await db.get(WardrobeSettings, user_id)
    climates = await db.scalars(select(ClimateProfile).order_by(ClimateProfile.region))
    return WardrobeSettingsResponse(
        region=settings.region if settings else DEFAULT_REGION,
        climates=[ClimateResponse.model_validate(climate) for climate in climates],
    )


@router.get("/wardrobe-settings", response_model=WardrobeSettingsResponse)
async def get_wardrobe_settings(
    db: DbSession, current_user: CurrentUser
) -> WardrobeSettingsResponse:
    return await _settings_response(db, current_user.id)


@router.patch("/wardrobe-settings", response_model=WardrobeSettingsResponse)
async def update_wardrobe_settings(
    request: WardrobeSettingsUpdate, db: DbSession, current_user: CurrentUser
) -> WardrobeSettingsResponse:
    settings = await db.get(WardrobeSettings, current_user.id)
    if settings is None:
        settings = WardrobeSettings(user_id=current_user.id, region=DEFAULT_REGION)
        db.add(settings)
    if request.region is not None:
        settings.region = request.region
    if request.multiplier is not None:
        climate = await db.scalar(
            select(ClimateProfile).where(ClimateProfile.region == settings.region)
        )
        climate.multiplier = request.multiplier
    # A climate profile is shared, so changing one recalculates everybody's items.
    await recalculate_items(db, None if request.multiplier is not None else current_user.id)
    return await _settings_response(db, current_user.id)


@router.get("/laundry", response_model=LaundryResponse)
async def get_laundry(db: DbSession, current_user: CurrentUser) -> LaundryResponse:
    items = await db.scalars(
        select(ClothingItem)
        .where(
            ClothingItem.user_id == current_user.id,
            ClothingItem.is_archived.is_(False),
            ClothingItem.wardrobe_status.in_(IN_BASKET),
        )
        .options(selectinload(ClothingItem.additional_images))
        .order_by(ClothingItem.last_worn_at.desc().nulls_last(), ClothingItem.id)
    )
    baskets: dict[str, list[ItemResponse]] = {name: [] for name in IN_BASKET}
    for item in items:
        baskets[item.wardrobe_status].append(ItemResponse.model_validate(item))
    return LaundryResponse(**baskets)


async def _own_items(db: DbSession, user_id: UUID, item_ids: list[UUID]) -> list[ClothingItem]:
    wanted = set(item_ids)
    items = list(
        await db.scalars(
            select(ClothingItem)
            .where(ClothingItem.id.in_(wanted), ClothingItem.user_id == user_id)
            .order_by(ClothingItem.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    )
    if len(items) != len(wanted):
        raise CodedHTTPException(status.HTTP_404_NOT_FOUND, "ITEM_NOT_FOUND", "Item not found")
    return items


@router.post("/laundry/wash", response_model=LaundryResult)
async def wash_items(
    request: LaundryWashRequest, db: DbSession, current_user: CurrentUser
) -> LaundryResult:
    """Mark items as washed. Items that are already clean are left alone."""
    items = await _own_items(db, current_user.id, request.item_ids)
    dirty = [item for item in items if item.wears_since_wash > 0 or item.sent_to_laundry]
    service = ItemService(db)
    today = get_user_today(current_user)
    for item in dirty:
        await service.log_wash(item, today, method=item.effective_care)
    return LaundryResult(updated=len(dirty))


@router.post("/laundry/send", response_model=LaundryResult)
async def send_items(
    request: LaundrySendRequest, db: DbSession, current_user: CurrentUser
) -> LaundryResult:
    """Put items in the basket by hand, or take them out again with sent=false."""
    items = await _own_items(db, current_user.id, request.item_ids)
    policy = await WashPolicy.load(db, current_user.id)
    updated = 0
    for item in items:
        if item.wardrobe_status in LIFECYCLE_STATUSES or item.sent_to_laundry == request.sent:
            continue
        item.sent_to_laundry = request.sent
        policy.apply(item)
        updated += 1
    await db.flush()
    return LaundryResult(updated=updated)
