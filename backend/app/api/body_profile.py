"""FORK: the body profile (spec §6). Every answer is for its owner only and is never cached."""

import asyncio
import logging
from typing import Annotated

from arq import create_pool
from fastapi import APIRouter, Depends, File, Response, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.config import get_settings
from app.database import DbSession
from app.models.body import BodyProfile, FitRule
from app.models.user import User
from app.schemas.body import (
    BodyProfileResponse,
    Contrast,
    Depth,
    FitAdvice,
    Measurements,
    PaletteResponse,
    PhotoKind,
    ProfileValues,
    Undertone,
)
from app.services import body_profile as service
from app.services.ai_service import AIDisabledError, require_internal_ai
from app.services.image_service import ImageService
from app.services.private_photos import delete_photo, photo_path, store_photo
from app.utils.auth import get_current_user
from app.utils.errors import CodedHTTPException, http_error
from app.utils.uploads import UploadTooLargeError, read_upload_within_limit
from app.workers.queues import TAGGING_QUEUE
from app.workers.settings import get_redis_settings

logger = logging.getLogger(__name__)

NO_STORE = "private, no-store"


def _never_cache(response: Response) -> None:
    response.headers["Cache-Control"] = NO_STORE


router = APIRouter(
    prefix="/body-profile", tags=["body profile"], dependencies=[Depends(_never_cache)]
)
CurrentUser = Annotated[User, Depends(get_current_user)]


async def _response(db: DbSession, user: User, profile: BodyProfile) -> BodyProfileResponse:
    draft = ProfileValues(**profile.draft) if profile.draft else None
    draft_palette = (
        await service.palette_for(db, draft.undertone, draft.contrast, draft.skin_depth)
        if draft
        else None
    )
    rules = await db.scalars(select(FitRule).order_by(FitRule.position))
    return BodyProfileResponse(
        measurements=user.body_measurements or {},
        ratios=service.ratios(user.body_measurements),
        measured_shape=await service.measured_shape(db, user.body_measurements),
        values=service.values_of(profile),
        season=profile.season,
        confirmed_at=profile.confirmed_at,
        draft=draft,
        draft_season=draft_palette.season if draft_palette else None,
        status=profile.status,
        error_code=profile.error_code,
        next_try_at=profile.next_try_at if profile.status == "waiting" else None,
        has_face_photo=bool(profile.face_photo),
        has_body_photo=bool(profile.body_photo),
        advice=[
            FitAdvice(shape=rule.shape, advice=rule.advice, good=rule.effect > 0) for rule in rules
        ],
    )


@router.get("", response_model=BodyProfileResponse)
async def read_profile(db: DbSession, current_user: CurrentUser) -> BodyProfileResponse:
    return await _response(db, current_user, await service.get_profile(db, current_user.id))


@router.put("", response_model=BodyProfileResponse)
async def confirm_profile(
    values: ProfileValues, db: DbSession, current_user: CurrentUser
) -> BodyProfileResponse:
    """Use these values from now on, whether they come from a draft or were typed in."""
    profile = await service.get_profile(db, current_user.id)
    await service.confirm(db, profile, values)
    await db.commit()
    return await _response(db, current_user, profile)


@router.put("/measurements", response_model=BodyProfileResponse)
async def save_measurements(
    data: Measurements, db: DbSession, current_user: CurrentUser
) -> BodyProfileResponse:
    # Keys this page does not know, such as upstream's free-text shoe size, stay as they are.
    stored = current_user.body_measurements or {}
    kept = {key: value for key, value in stored.items() if key not in Measurements.model_fields}
    current_user.body_measurements = kept | data.model_dump(exclude_none=True) or None
    await db.commit()
    profile = await service.get_profile(db, current_user.id)
    return await _response(db, current_user, profile)


@router.get("/palette", response_model=PaletteResponse)
async def read_palette(
    undertone: Undertone,
    contrast: Contrast,
    skin_depth: Depth,
    db: DbSession,
    current_user: CurrentUser,
) -> PaletteResponse:
    palette = await service.palette_for(db, undertone, contrast, skin_depth)
    if palette is None:
        raise CodedHTTPException(status.HTTP_404_NOT_FOUND, "INVALID_INPUT", "No palette fits")
    return PaletteResponse(
        season=palette.season, best_colors=palette.best_colors, avoid_colors=palette.avoid_colors
    )


@router.post("/photos/{kind}", response_model=BodyProfileResponse)
async def upload_photo(
    kind: PhotoKind, db: DbSession, current_user: CurrentUser, image: Annotated[UploadFile, File()]
) -> BodyProfileResponse:
    try:
        content = await read_upload_within_limit(image, get_settings().max_upload_size_mb)
    except UploadTooLargeError as e:
        raise http_error(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, e, "IMAGE_TOO_LARGE") from None
    if not ImageService().validate_image(content, image.content_type or ""):
        raise CodedHTTPException(
            status.HTTP_400_BAD_REQUEST, "INVALID_IMAGE", "Use a JPEG, PNG, WebP or HEIC photo"
        )
    try:
        name = await asyncio.to_thread(
            store_photo, current_user.id, kind, content, image.filename or "photo.jpg"
        )
    except (ValueError, OSError) as e:
        raise http_error(status.HTTP_400_BAD_REQUEST, e, "INVALID_IMAGE") from None
    return await _set_photo(db, current_user, kind, name)


@router.get("/photos/{kind}", response_class=FileResponse)
async def read_photo(kind: PhotoKind, db: DbSession, current_user: CurrentUser) -> FileResponse:
    profile = await service.get_profile(db, current_user.id)
    name = getattr(profile, f"{kind}_photo")
    path = photo_path(current_user.id, name) if name else None
    if path is None or not path.is_file():
        raise CodedHTTPException(status.HTTP_404_NOT_FOUND, "IMAGE_FILE_MISSING", "No photo")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": NO_STORE})


@router.delete("/photos/{kind}", response_model=BodyProfileResponse)
async def remove_photo(
    kind: PhotoKind, db: DbSession, current_user: CurrentUser
) -> BodyProfileResponse:
    return await _set_photo(db, current_user, kind, None)


async def _set_photo(db: DbSession, user: User, kind: str, name: str | None) -> BodyProfileResponse:
    profile = await service.get_profile(db, user.id)
    old = getattr(profile, f"{kind}_photo")
    setattr(profile, f"{kind}_photo", name)
    if profile.status in service.OPEN_STATES:
        service.stop_analysis(profile)
    try:
        await db.commit()
    except Exception:
        delete_photo(user.id, name)
        raise
    delete_photo(user.id, old)
    return await _response(db, user, profile)


@router.post("/analyse", response_model=BodyProfileResponse)
async def analyse(db: DbSession, current_user: CurrentUser) -> BodyProfileResponse:
    profile = await service.get_profile(db, current_user.id)
    try:
        queued = await service.request_analysis(db, current_user, profile)
        if queued:
            require_internal_ai("vision")
    except AIDisabledError as e:
        raise http_error(status.HTTP_409_CONFLICT, e, "AI_VISION_DISABLED") from None
    except ValueError as e:
        raise http_error(status.HTTP_400_BAD_REQUEST, e, "INVALID_INPUT") from None
    await db.commit()
    if queued:
        await _start_job(current_user)
    return await _response(db, current_user, profile)


async def _start_job(user: User) -> None:
    try:
        redis = await create_pool(get_redis_settings())
        try:
            await redis.enqueue_job("analyse_body_profile", str(user.id), _queue_name=TAGGING_QUEUE)
        finally:
            await redis.aclose()
    except Exception as e:
        # Not lost: the worker looks for waiting profiles every five minutes.
        logger.warning("Could not start the body profile analysis now: %s", type(e).__name__)
