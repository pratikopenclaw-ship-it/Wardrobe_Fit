"""FORK: gap report, reuse list, essentials and stores (spec §8 to §10)."""

from datetime import timedelta
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import selectinload

from app.database import DbSession
from app.models.item import ClothingItem, WardrobeStatus
from app.models.shopping import Essential, ReuseSnooze, Store
from app.models.user import User
from app.models.wardrobe import WardrobeSettings
from app.schemas.item import ItemResponse
from app.schemas.shopping import (
    EssentialFields,
    EssentialResponse,
    EssentialUpdate,
    GapReport,
    GapResponse,
    OccasionCoverage,
    Rescue,
    ReuseCandidate,
    ReuseResponse,
    ReuseResult,
    ShopLinkResponse,
    StoreFields,
    StoreResponse,
    StoreUpdate,
)
from app.services.item_service import ItemService
from app.services.outfit_engine.context import load_rules
from app.services.wardrobe_gaps.service import analyse
from app.services.wardrobe_gaps.shops import search_links
from app.services.wash_rules import DEFAULT_REGION
from app.utils.auth import get_current_user
from app.utils.errors import CodedHTTPException
from app.utils.timezone import get_user_today

router = APIRouter(tags=["shopping"])
CurrentUser = Annotated[User, Depends(get_current_user)]

REUSED = "reused"
# Fields that may be emptied. A null for any other one means "no change".
_CLEARABLE = frozenset({"subtype", "pattern"})


@router.get("/wardrobe-gaps", response_model=GapReport)
async def get_gaps(db: DbSession, current_user: CurrentUser) -> GapReport:
    analysis = await analyse(db, current_user)
    settings = await db.get(WardrobeSettings, current_user.id)
    stores = list(
        await db.scalars(select(Store).where(Store.is_active).order_by(Store.position, Store.key))
    )
    coverage = analysis.coverage
    minimum = int(analysis.limits["coverage_min"])
    return GapReport(
        region=settings.region if settings else DEFAULT_REGION,
        item_count=len(analysis.items),
        has_palette=analysis.has_palette,
        coverage_min=minimum,
        occasions=[
            OccasionCoverage(
                key=occasion.key,
                name=occasion.name,
                outfits=coverage.outfits[occasion.key],
                is_low=coverage.outfits[occasion.key] < minimum,
                has_shoes=coverage.has_shoes[occasion.key],
            )
            for occasion in coverage.occasions
        ],
        gaps=[
            GapResponse(
                key=gap.key,
                source=gap.source,
                kind=gap.kind,
                name=gap.name,
                type=gap.item.type,
                color=gap.color,
                color_name=gap.color_name,
                outfits=gap.outfits,
                by_occasion=gap.by_occasion,
                avoid_color=gap.avoid_color,
                links=[
                    ShopLinkResponse.model_validate(link)
                    for link in search_links(stores, gap.item, gap.color)
                ],
            )
            for gap in analysis.gaps
        ],
    )


@router.get("/reuse", response_model=ReuseResponse)
async def get_reuse(db: DbSession, current_user: CurrentUser) -> ReuseResponse:
    analysis = await analyse(db, current_user)
    candidates = await analysis.candidates(db, get_user_today(current_user))
    sent = await db.scalars(
        select(ClothingItem)
        .where(
            ClothingItem.user_id == current_user.id,
            ClothingItem.wardrobe_status == WardrobeStatus.reused,
        )
        .options(selectinload(ClothingItem.additional_images))
        .order_by(ClothingItem.archived_at.desc().nulls_last(), ClothingItem.id)
    )
    return ReuseResponse(
        snooze_days=int(analysis.limits["reuse_snooze_days"]),
        candidates=[
            ReuseCandidate(
                item=ItemResponse.model_validate(candidate.item),
                outfits=candidate.outfits,
                idle_days=candidate.idle_days,
                avoid_color=candidate.avoid_color,
                rescue=[
                    Rescue(
                        key=gap.key,
                        source=gap.source,
                        name=gap.name,
                        color_name=gap.color_name,
                        outfits=outfits,
                    )
                    for gap, outfits in candidate.rescue
                ],
            )
            for candidate in candidates
        ],
        sent=[ItemResponse.model_validate(item) for item in sent],
    )


async def _own_item(db: DbSession, user: User, item_id: UUID) -> ClothingItem:
    item = await db.scalar(
        select(ClothingItem)
        .where(ClothingItem.id == item_id, ClothingItem.user_id == user.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if item is None:
        raise CodedHTTPException(status.HTTP_404_NOT_FOUND, "ITEM_NOT_FOUND", "Item not found")
    return item


@router.post("/reuse/{item_id}/keep", response_model=ReuseResult)
async def keep_item(item_id: UUID, db: DbSession, current_user: CurrentUser) -> ReuseResult:
    """Leave the item alone for a while (spec §9)."""
    item = await _own_item(db, current_user, item_id)
    limits, _ = await load_rules(db)
    until = get_user_today(current_user) + timedelta(days=int(limits["reuse_snooze_days"]))
    row = insert(ReuseSnooze).values(item_id=item.id, until=until)
    await db.execute(
        row.on_conflict_do_update(index_elements=["item_id"], set_={"until": row.excluded.until})
    )
    return ReuseResult(item_id=item.id)


@router.post("/reuse/{item_id}/send", response_model=ReuseResult)
async def send_for_reuse(item_id: UUID, db: DbSession, current_user: CurrentUser) -> ReuseResult:
    """The user gives the item away. It leaves the wardrobe but is never deleted."""
    item = await _own_item(db, current_user, item_id)
    if item.is_archived and item.wardrobe_status != WardrobeStatus.reused:
        raise CodedHTTPException(status.HTTP_409_CONFLICT, "ITEM_ARCHIVED", "Item is archived")
    if item.wardrobe_status != WardrobeStatus.reused:
        item.wardrobe_status = WardrobeStatus.reused.value
        await ItemService(db).archive(item, REUSED)
    return ReuseResult(item_id=item.id)


@router.post("/reuse/{item_id}/restore", response_model=ReuseResult)
async def restore_item(item_id: UUID, db: DbSession, current_user: CurrentUser) -> ReuseResult:
    item = await _own_item(db, current_user, item_id)
    if item.wardrobe_status == WardrobeStatus.reused:
        await ItemService(db).restore(item)
    return ReuseResult(item_id=item.id)


async def _add(db: DbSession, model: type, request: BaseModel):
    last = await db.scalar(select(func.max(model.position)))
    row = model(
        key=f"own-{uuid4().hex[:12]}",
        position=0 if last is None else last + 1,
        **request.model_dump(),
    )
    db.add(row)
    await db.flush()
    return row


async def _find(db: DbSession, model: type, key: str):
    row = await db.get(model, key, with_for_update=True)
    if row is None:
        raise CodedHTTPException(
            status.HTTP_404_NOT_FOUND, "SHOPPING_ENTRY_NOT_FOUND", "Entry not found"
        )
    return row


async def _edit(db: DbSession, model: type, key: str, request: BaseModel):
    row = await _find(db, model, key)
    for field, value in request.model_dump(exclude_unset=True).items():
        if value is not None or field in _CLEARABLE:
            setattr(row, field, value)
    await db.flush()
    return row


async def _remove(db: DbSession, model: type, key: str) -> None:
    await db.delete(await _find(db, model, key))
    await db.flush()


@router.get("/essentials", response_model=list[EssentialResponse])
async def list_essentials(db: DbSession, current_user: CurrentUser) -> list[Essential]:
    return list(await db.scalars(select(Essential).order_by(Essential.position, Essential.key)))


@router.post("/essentials", response_model=EssentialResponse, status_code=status.HTTP_201_CREATED)
async def add_essential(
    request: EssentialFields, db: DbSession, current_user: CurrentUser
) -> Essential:
    return await _add(db, Essential, request)


@router.patch("/essentials/{key}", response_model=EssentialResponse)
async def update_essential(
    key: str, request: EssentialUpdate, db: DbSession, current_user: CurrentUser
) -> Essential:
    return await _edit(db, Essential, key, request)


@router.delete("/essentials/{key}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_essential(key: str, db: DbSession, current_user: CurrentUser) -> None:
    await _remove(db, Essential, key)


@router.get("/stores", response_model=list[StoreResponse])
async def list_stores(db: DbSession, current_user: CurrentUser) -> list[Store]:
    return list(await db.scalars(select(Store).order_by(Store.position, Store.key)))


@router.post("/stores", response_model=StoreResponse, status_code=status.HTTP_201_CREATED)
async def add_store(request: StoreFields, db: DbSession, current_user: CurrentUser) -> Store:
    return await _add(db, Store, request)


@router.patch("/stores/{key}", response_model=StoreResponse)
async def update_store(
    key: str, request: StoreUpdate, db: DbSession, current_user: CurrentUser
) -> Store:
    return await _edit(db, Store, key, request)


@router.delete("/stores/{key}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_store(key: str, db: DbSession, current_user: CurrentUser) -> None:
    await _remove(db, Store, key)
