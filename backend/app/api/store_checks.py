"""FORK: the in-store check, "should I buy this?" (spec §11)."""

import asyncio
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    Form,
    Query,
    Response,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.config import get_settings
from app.database import DbSession
from app.models.item import ClothingItem
from app.models.store_check import StoreCheck
from app.models.user import User
from app.models.wardrobe import WardrobeSettings
from app.schemas.item import ItemResponse
from app.schemas.store_check import (
    CheckResponse,
    CheckResult,
    CheckUpdate,
    Outcome,
    OutcomeUpdate,
    Price,
    PriceSearchRequest,
    PriceSearchState,
    PriceSearchUsageResponse,
    PriceSearchView,
    SeenTags,
    Size,
)
from app.services.image_service import ImageService
from app.services.price_search import phrase as price_phrase
from app.services.price_search import service as price_search
from app.services.private_photos import delete_photo, photo_path, store_photo
from app.services.store_check import service
from app.services.wash_rules import DEFAULT_REGION
from app.utils.auth import get_current_user
from app.utils.errors import CodedHTTPException, http_error
from app.utils.uploads import UploadTooLargeError, read_upload_within_limit

NO_STORE = "private, no-store"
CURRENCIES = {"DE": "EUR", "IN": "INR"}
SHOWN = 30


def _never_cache(response: Response) -> None:
    # The results hold fit advice, and the photo may show the user.
    response.headers["Cache-Control"] = NO_STORE


router = APIRouter(
    prefix="/store-checks", tags=["in-store check"], dependencies=[Depends(_never_cache)]
)
CurrentUser = Annotated[User, Depends(get_current_user)]


async def _responses(db: DbSession, user: User, checks: list[StoreCheck]) -> list[CheckResponse]:
    ids = {UUID(i) for check in checks if check.result for i in check.result["duplicate_ids"]}
    items = {
        str(item.id): ItemResponse.model_validate(item)
        for item in await db.scalars(
            select(ClothingItem)
            .where(ClothingItem.id.in_(ids), ClothingItem.user_id == user.id)
            .options(selectinload(ClothingItem.additional_images))
        )
    }

    def result(check: StoreCheck) -> CheckResult | None:
        if check.result is None:
            return None
        twins = [items[i] for i in check.result["duplicate_ids"] if i in items]
        return CheckResult(**check.result, duplicates=twins)

    return [
        CheckResponse(
            id=check.id,
            created_at=check.created_at,
            shows_me=check.shows_me,
            price=check.price,
            currency=check.currency,
            size=check.size,
            status=check.status,
            error=check.error,
            engine=check.engine,
            tags=SeenTags(
                **{n: check.tags.get(n) for n in ("type", "primary_color", "pattern", "formality")},
                fit=(check.tags.get("tags") or {}).get("fit"),
            ),
            # While the photo is read again, the old verdict says nothing.
            result=result(check) if check.status == "done" else None,
            item_id=check.item_id,
            outcome=check.outcome,
            outcome_reason=check.outcome_reason,
            outcome_note=check.outcome_note,
        )
        for check in checks
    ]


async def _response(db: DbSession, user: User, check: StoreCheck) -> CheckResponse:
    return (await _responses(db, user, [check]))[0]


async def _own(db: DbSession, user: User, check_id: UUID, *, lock: bool = False) -> StoreCheck:
    await service.give_up_lost(db, user.id)
    query = select(StoreCheck).where(StoreCheck.id == check_id, StoreCheck.user_id == user.id)
    if lock:
        query = query.with_for_update()
    check = await db.scalar(query.execution_options(populate_existing=True))
    if check is None:
        raise CodedHTTPException(
            status.HTTP_404_NOT_FOUND, "STORE_CHECK_NOT_FOUND", "Check not found"
        )
    return check


def _refuse_bought(check: StoreCheck) -> None:
    if check.item_id is not None:
        raise CodedHTTPException(
            status.HTTP_409_CONFLICT, "STORE_CHECK_BOUGHT", "This is in the wardrobe already"
        )


async def _read_image(image: UploadFile) -> bytes:
    try:
        content = await read_upload_within_limit(image, get_settings().max_upload_size_mb)
    except UploadTooLargeError as e:
        raise http_error(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, e, "IMAGE_TOO_LARGE") from None
    if not ImageService().validate_image(content, image.content_type or ""):
        raise CodedHTTPException(
            status.HTTP_400_BAD_REQUEST, "INVALID_IMAGE", "Use a JPEG, PNG, WebP or HEIC photo"
        )
    return content


@router.post("", response_model=CheckResponse, status_code=status.HTTP_201_CREATED)
async def create_check(
    db: DbSession,
    current_user: CurrentUser,
    tasks: BackgroundTasks,
    image: Annotated[UploadFile, File()],
    # No default: a client that forgets it must fail, or a photo of the user could end up in the wardrobe.
    shows_me: Annotated[bool, Form()],
    price: Annotated[Price | None, Form()] = None,
    size: Annotated[Size | None, Form()] = None,
) -> CheckResponse:
    """Store the photo and answer at once. The photo is read afterwards; ask for the result."""
    content = await _read_image(image)
    try:
        name = await asyncio.to_thread(
            store_photo, current_user.id, "check", content, image.filename or "photo.jpg"
        )
    except (ValueError, OSError) as e:
        raise http_error(status.HTTP_400_BAD_REQUEST, e, "INVALID_IMAGE") from None
    try:
        settings = await db.get(WardrobeSettings, current_user.id)
        check = StoreCheck(
            user_id=current_user.id,
            shows_me=shows_me,
            photo=name,
            price=price,
            currency=CURRENCIES.get(settings.region if settings else DEFAULT_REGION, "EUR"),
            size=size or None,
            tags={},
        )
        token = service.start_reading(check)
        db.add(check)
        await db.commit()
    except Exception:
        delete_photo(current_user.id, name)
        raise
    tasks.add_task(service.run_reader, check.id, token)
    return await _response(db, current_user, check)


@router.get("", response_model=list[CheckResponse])
async def list_checks(
    db: DbSession, current_user: CurrentUser, outcome: Annotated[Outcome | None, Query()] = None
) -> list[CheckResponse]:
    """The latest checks, newest first. `outcome` keeps only open, bought or not bought ones."""
    await service.give_up_lost(db, current_user.id)
    query = select(StoreCheck).where(StoreCheck.user_id == current_user.id)
    if outcome is not None:
        query = query.where(StoreCheck.outcome == outcome)
    checks = await db.scalars(
        query.order_by(StoreCheck.created_at.desc(), StoreCheck.id)
        .limit(SHOWN)
        .execution_options(populate_existing=True)
    )
    return await _responses(db, current_user, list(checks))


@router.get("/price-search", response_model=PriceSearchUsageResponse)
async def price_search_usage(db: DbSession, current_user: CurrentUser) -> dict:
    """Whether "find it cheaper online" is set up, and how many searches this month used."""
    return await price_search.usage(db)


@router.get("/{check_id}", response_model=CheckResponse)
async def read_check(check_id: UUID, db: DbSession, current_user: CurrentUser) -> CheckResponse:
    return await _response(db, current_user, await _own(db, current_user, check_id))


@router.get("/{check_id}/photo", response_class=FileResponse)
async def read_check_photo(
    check_id: UUID, db: DbSession, current_user: CurrentUser
) -> FileResponse:
    check = await _own(db, current_user, check_id)
    path = photo_path(current_user.id, check.photo)
    if not path.is_file():
        raise CodedHTTPException(status.HTTP_404_NOT_FOUND, "IMAGE_FILE_MISSING", "No photo")
    return FileResponse(path, media_type="image/jpeg", headers={"Cache-Control": NO_STORE})


@router.patch("/{check_id}", response_model=CheckResponse)
async def update_check(
    check_id: UUID, request: CheckUpdate, db: DbSession, current_user: CurrentUser
) -> CheckResponse:
    """Say what the item is, or add a price or size. The verdict is worked out again."""
    check = await _own(db, current_user, check_id, lock=True)
    _refuse_bought(check)
    if "price" in request.model_fields_set:
        check.price = request.price
    if "size" in request.model_fields_set:
        check.size = request.size or None
    if request.tags:
        await service.set_tags(db, current_user, check, request.tags)
    elif check.status == "done":
        await service.judge(db, current_user, check)
    await db.flush()
    return await _response(db, current_user, check)


@router.post("/{check_id}/read", response_model=CheckResponse)
async def read_again(
    check_id: UUID, db: DbSession, current_user: CurrentUser, tasks: BackgroundTasks
) -> CheckResponse:
    """Have the photo read once more, for example now that the Mac is awake."""
    check = await _own(db, current_user, check_id, lock=True)
    _refuse_bought(check)
    if check.status != "reading":
        token = service.start_reading(check)
        await db.commit()
        tasks.add_task(service.run_reader, check.id, token)
    return await _response(db, current_user, check)


@router.post("/{check_id}/buy", response_model=CheckResponse)
async def buy(
    check_id: UUID,
    db: DbSession,
    current_user: CurrentUser,
    image: Annotated[UploadFile | None, File()] = None,
) -> CheckResponse:
    """Add the item to the wardrobe. A second tap changes nothing."""
    check = await _own(db, current_user, check_id, lock=True)
    if check.item_id is not None:
        return await _response(db, current_user, check)
    if check.status != "done":
        raise CodedHTTPException(
            status.HTTP_409_CONFLICT, "STORE_CHECK_NOT_READY", "There is no verdict yet"
        )
    if image is not None:
        content, filename = await _read_image(image), image.filename or "photo.jpg"
    elif check.shows_me:
        # Wardrobe photos have links that work without a login, and other rules than these.
        raise CodedHTTPException(
            status.HTTP_400_BAD_REQUEST,
            "STORE_CHECK_NEEDS_PHOTO",
            "You are in this photo. Add one of the item alone",
        )
    else:
        path: Path = photo_path(current_user.id, check.photo)
        if not path.is_file():
            raise CodedHTTPException(status.HTTP_404_NOT_FOUND, "IMAGE_FILE_MISSING", "No photo")
        content, filename = await asyncio.to_thread(path.read_bytes), path.name
    images = ImageService()
    try:
        paths = await images.process_and_store(current_user.id, content, filename)
    except (ValueError, OSError) as e:
        raise http_error(status.HTTP_400_BAD_REQUEST, e, "INVALID_IMAGE") from None
    try:
        await service.buy(db, current_user, check, paths)
        await db.commit()
    except Exception:
        images.delete_images({k: v for k, v in paths.items() if k != "image_hash"})
        raise
    return await _response(db, current_user, check)


@router.delete("/{check_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_check(check_id: UUID, db: DbSession, current_user: CurrentUser) -> None:
    """Remove the check and its photo. A bought item stays in the wardrobe."""
    check = await _own(db, current_user, check_id, lock=True)
    name = check.photo
    await db.delete(check)
    await db.commit()
    delete_photo(current_user.id, name)


@router.post("/{check_id}/outcome", response_model=CheckResponse)
async def set_outcome(
    check_id: UUID, request: OutcomeUpdate, db: DbSession, current_user: CurrentUser
) -> CheckResponse:
    """Didn't buy it (with a reason), or open again. A bought check stays bought."""
    check = await _own(db, current_user, check_id, lock=True)
    _refuse_bought(check)
    check.outcome = request.outcome
    check.outcome_reason = request.reason if request.outcome == "not_bought" else None
    check.outcome_note = (request.note or None) if request.outcome == "not_bought" else None
    await db.flush()
    return await _response(db, current_user, check)


async def _price_view(db: DbSession, check: StoreCheck) -> PriceSearchView | None:
    if not check.price_search:
        return None
    trusted = await price_search.trusted_names(db, check.price_search["country"])
    found = price_search.view(check, trusted)
    return PriceSearchView.model_validate(found) if found else None


@router.get("/{check_id}/price-search", response_model=PriceSearchState)
async def read_price_search(
    check_id: UUID, db: DbSession, current_user: CurrentUser
) -> PriceSearchState:
    """The suggested search words and the last offers found for this check."""
    check = await _own(db, current_user, check_id)
    market = await price_search.market_for(db, current_user)
    return PriceSearchState(
        available=price_search.get_provider() is not None,
        suggested=price_phrase.suggest(market.country, check.tags),
        needs_own_words=check.shows_me,
        last=await _price_view(db, check),
    )


@router.post("/{check_id}/price-search", response_model=PriceSearchView)
async def search_prices(
    check_id: UUID, request: PriceSearchRequest, db: DbSession, current_user: CurrentUser
) -> PriceSearchView:
    """Look for the item online. Only the words and the country are sent, never the photo."""
    check = await _own(db, current_user, check_id, lock=True)
    await price_search.search(db, current_user, check, request.phrase)
    await db.flush()
    view = await _price_view(db, check)
    assert view is not None
    return view
