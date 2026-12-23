"""FORK: "See it on me" (spec §13 phase 6). The render runs on the Mac, never anywhere else."""

import logging
from datetime import datetime
from typing import Annotated
from uuid import UUID

from arq import create_pool
from fastapi import APIRouter, Depends, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.config import get_settings
from app.database import DbSession
from app.models.item import ClothingItem
from app.models.store_check import StoreCheck
from app.models.tryon import TryOnRender
from app.models.user import User
from app.services import tryon
from app.utils.auth import get_current_user
from app.utils.errors import CodedHTTPException, http_error
from app.utils.signed_urls import sign_image_url
from app.workers.queues import TRYON_QUEUE
from app.workers.settings import get_redis_settings

logger = logging.getLogger(__name__)

NOTE = "Shows colour and style, not real size or fit."


def _never_cache(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"


router = APIRouter(prefix="/tryon", tags=["try-on"], dependencies=[Depends(_never_cache)])
CurrentUser = Annotated[User, Depends(get_current_user)]


class TryOnRequest(BaseModel):
    item_ids: list[UUID] = Field(default_factory=list, max_length=12)
    # Shop check: the photographed item, worn with the best match from the wardrobe
    store_check_id: UUID | None = None
    # The suggestion's occasion, kept so the look can be worn from My looks
    occasion: str | None = Field(default=None, max_length=50)


class LookupRequest(BaseModel):
    item_ids: list[UUID] = Field(min_length=1, max_length=12)


class LookItem(BaseModel):
    id: UUID
    name: str
    thumbnail_url: str | None


class TryOnResponse(BaseModel):
    id: UUID
    number: int
    status: str
    error_code: str | None
    image_url: str | None
    garments: int
    estimate_seconds: int
    occasion: str | None
    # The wardrobe items in the picture, and those left out of it (shoes, accessories)
    items: list[LookItem]
    not_shown: list[LookItem]
    # A shop check's item is in it, so it can't be worn from My looks
    from_check: bool
    created_at: datetime
    note: str = NOTE


def _look_item(item: ClothingItem) -> LookItem:
    thumbnail = item.thumbnail_path or item.image_path
    return LookItem(
        id=item.id,
        name=item.name or item.subtype or item.type,
        thumbnail_url=sign_image_url(thumbnail) if thumbnail else None,
    )


async def _response(db: DbSession, render: TryOnRender) -> TryOnResponse:
    shown = [UUID(ref) for ref in render.garments if not ref.startswith("check:")]
    left_out = [UUID(ref) for ref in render.not_shown]
    wanted = shown + left_out
    found = (
        {
            item.id: item
            for item in await db.scalars(
                select(ClothingItem).where(
                    ClothingItem.user_id == render.user_id, ClothingItem.id.in_(wanted)
                )
            )
        }
        if wanted
        else {}
    )
    return TryOnResponse(
        id=render.id,
        number=render.number,
        status=render.status,
        error_code=render.error_code,
        image_url=sign_image_url(render.image_path) if render.image_path else None,
        garments=len(render.garments),
        estimate_seconds=tryon.estimate_seconds(len(render.garments)),
        occasion=render.occasion,
        items=[_look_item(found[i]) for i in shown if i in found],
        not_shown=[_look_item(found[i]) for i in left_out if i in found],
        from_check=len(shown) != len(render.garments),
        created_at=render.created_at,
    )


async def _start_job(render: TryOnRender) -> None:
    try:
        redis = await create_pool(get_redis_settings())
        try:
            await redis.enqueue_job("render_tryon", str(render.id), _queue_name=TRYON_QUEUE)
        finally:
            await redis.aclose()
    except Exception as e:
        # Not lost: the try-on worker looks for queued renders every five minutes.
        logger.warning("Could not start the try-on now: %s", type(e).__name__)


@router.post("", response_model=TryOnResponse)
async def start(body: TryOnRequest, db: DbSession, current_user: CurrentUser) -> TryOnResponse:
    """Re-uses the picture of this look if there is one, otherwise queues it for the Mac."""
    if not get_settings().tryon_base_url:
        raise CodedHTTPException(status.HTTP_409_CONFLICT, "TRYON_DISABLED", "Try-on is not set up")
    check = None
    if body.store_check_id is not None:
        check = await db.get(StoreCheck, body.store_check_id)
        if check is None or check.user_id != current_user.id:
            raise CodedHTTPException(
                status.HTTP_404_NOT_FOUND, "STORE_CHECK_NOT_FOUND", "Check not found"
            )
    try:
        render, queued = await tryon.request(
            db, current_user.id, body.item_ids, check, body.occasion
        )
    except tryon.NoBodyPhotoError as e:
        raise http_error(status.HTTP_409_CONFLICT, e, "NO_BODY_PHOTO") from None
    except ValueError as e:
        raise http_error(status.HTTP_400_BAD_REQUEST, e, "INVALID_INPUT") from None
    await db.commit()
    if queued:
        await _start_job(render)
    return await _response(db, render)


@router.post("/lookup", response_model=TryOnResponse | None)
async def lookup(
    body: LookupRequest, db: DbSession, current_user: CurrentUser
) -> TryOnResponse | None:
    """The saved look for these items, or null. Never starts a render."""
    render = await tryon.find(db, current_user.id, body.item_ids)
    return await _response(db, render) if render is not None else None


@router.get("/looks", response_model=list[TryOnResponse])
async def my_looks(db: DbSession, current_user: CurrentUser) -> list[TryOnResponse]:
    return [await _response(db, render) for render in await tryon.looks(db, current_user.id)]


async def _own(db: DbSession, render_id: UUID, user: User) -> TryOnRender:
    render = await db.get(TryOnRender, render_id)
    if render is None or render.user_id != user.id:
        raise CodedHTTPException(status.HTTP_404_NOT_FOUND, "TRYON_NOT_FOUND", "Try-on not found")
    return render


@router.get("/{render_id}", response_model=TryOnResponse)
async def get(render_id: UUID, db: DbSession, current_user: CurrentUser) -> TryOnResponse:
    return await _response(db, await _own(db, render_id, current_user))


@router.delete("/{render_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete(render_id: UUID, db: DbSession, current_user: CurrentUser) -> Response:
    await tryon.delete(db, await _own(db, render_id, current_user))
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
