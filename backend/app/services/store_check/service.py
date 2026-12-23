"""Reads the photo, works out the verdict, and turns a purchase into an item.

The photo is read after the upload has been answered, so a bad connection in the shop loses
nothing. Without any AI the user says what the item is, and the rules do the rest.
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import async_session_maker
from app.models.item import ClothingItem, ItemStatus, TaggedBy, TaggingStatus
from app.models.preference import UserPreference
from app.models.store_check import StoreCheck
from app.models.user import User
from app.models.wardrobe import OccasionRule
from app.schemas.item import ItemCreate
from app.schemas.store_check import CheckTags
from app.services.ai_privacy import (
    PrivacyClass,
    answers,
    endpoints_for,
    loggable,
)
from app.services.ai_service import (
    AIService,
    ClothingTags,
    require_internal_ai,
)
from app.services.garment_colors import sync_color_details
from app.services.garment_tags import (
    apply_garment_tags,
    fitting_occasions,
    is_complete,
    resolve_category,
)
from app.services.item_service import ItemService
from app.services.outfit_engine.personal import load_personal
from app.services.private_photos import photo_path
from app.services.store_check.verdict import evaluate
from app.services.wardrobe_gaps.service import analyse
from app.services.wash_rules import WashPolicy
from app.utils.errors import Coded
from app.utils.locale import DEFAULT_LOCALE
from app.utils.timezone import get_user_today
from app.workers.tagging import _failure_code, tags_to_item_fields

logger = logging.getLogger(__name__)

PRIVACY = PrivacyClass.personal
TIME_LIMIT_S = 100
# A restart of the backend loses the reader, so a check does not wait longer than this.
GIVE_UP_AFTER = timedelta(seconds=TIME_LIMIT_S + 20)

ITEM_COLUMNS = (
    "type", "subtype", "category", "primary_color", "colors", "color_details", "pattern",
    "material", "style", "formality", "season", "occasions", "care", "tags",
)  # fmt: skip


class NoAIError(Coded, RuntimeError):
    code = "AI_UNREACHABLE"


async def read_photo(
    path: Path, endpoints: list[dict] | None, occasions: list[str]
) -> ClothingTags:
    """The tags from the Mac. `personal` for every photo, because none of them may leave home."""
    require_internal_ai("vision")
    service = AIService(endpoints=endpoints)
    service.tagging_occasions = occasions
    allowed = endpoints_for(PRIVACY, service._endpoints, vision=True)
    up = await asyncio.gather(*(answers(endpoint.url) for endpoint in allowed))
    service._endpoints = [endpoint for endpoint, ok in zip(allowed, up, strict=True) if ok]
    if not service._endpoints:
        raise NoAIError("No local AI answers")
    return await service.analyze_image(
        path, locale=DEFAULT_LOCALE, privacy_class=PRIVACY, describe=False
    )


def _columns(item: ClothingItem) -> dict:
    return {name: getattr(item, name) for name in ITEM_COLUMNS}


def _virtual(columns: dict) -> ClothingItem:
    """The purchase as an item. It is never added to a session."""
    return ClothingItem(id=uuid4(), **columns)


async def _rules(db: AsyncSession) -> list[OccasionRule]:
    return list(await db.scalars(select(OccasionRule)))


async def _from_ai(db: AsyncSession, user: User, tags: ClothingTags) -> dict:
    fields = tags_to_item_fields(tags)
    item = _virtual({name: value for name, value in fields.items() if name in ITEM_COLUMNS})
    policy = await WashPolicy.load(db, user.id)
    apply_garment_tags(item, tags.garment, policy, await _rules(db), may_set=lambda *_: True)
    return _columns(item)


async def _from_user(db: AsyncSession, seen: dict, tags: CheckTags) -> dict:
    """What the user says wins. The rest of what the AI saw stays while the type is the same."""
    if seen.get("type") != tags.type:
        seen = {name: seen.get(name) for name in ("colors", "color_details", "material")}
    item = _virtual({name: seen.get(name) for name in ITEM_COLUMNS})
    item.type, item.primary_color = tags.type, tags.primary_color
    item.pattern, item.formality = tags.pattern, tags.formality
    colors = item.colors or []
    item.colors = colors if tags.primary_color in colors else [tags.primary_color]
    item.color_details = sync_color_details(item.color_details, item.colors)
    item.category = resolve_category(item.type, item.category)
    item.occasions = fitting_occasions(item, item.occasions or [], await _rules(db))
    item.style, item.season = item.style or [], item.season or []
    item.tags = {
        **(item.tags or {}),
        **{n: getattr(item, n) for n in ("colors", "pattern", "material", "style", "season")},
        "formality": tags.formality,
        "fit": tags.fit,
    }
    return _columns(item)


async def judge(db: AsyncSession, user: User, check: StoreCheck) -> None:
    """Work out the verdict against the wardrobe as it is now."""
    analysis = await analyse(db, user)
    personal = await load_personal(db, user.id)
    check.result = await asyncio.to_thread(
        evaluate, _virtual(check.tags), analysis, personal, check.price
    )
    check.status = "done"
    check.started_at = None
    check.error = None


async def set_tags(db: AsyncSession, user: User, check: StoreCheck, tags: CheckTags) -> None:
    check.tags = await _from_user(db, check.tags, tags)
    check.engine = "rules"
    await judge(db, user, check)


def start_reading(check: StoreCheck) -> datetime:
    """Returns what the reader has to show to store its answer."""
    check.status = "reading"
    check.error = None
    check.started_at = datetime.now(UTC)
    return check.started_at


async def give_up_lost(db: AsyncSession, user_id: UUID) -> None:
    await db.execute(
        update(StoreCheck)
        .where(
            StoreCheck.user_id == user_id,
            StoreCheck.status == "reading",
            StoreCheck.started_at < datetime.now(UTC) - GIVE_UP_AFTER,
        )
        .values(
            status="needs_tags",
            started_at=None,
            error={"code": "ANALYSIS_TIMED_OUT", "params": {}},
        )
    )


async def run_reader(check_id: UUID, token: datetime) -> None:
    """Runs after the response, so it has its own sessions and must not raise."""
    try:
        await _run_reader(check_id, token)
    except Exception as e:
        # Type only: the message could hold body data. The check gives up by itself.
        logger.error("In-store check %s failed: %s", check_id, type(e).__name__)


async def _run_reader(check_id: UUID, token: datetime) -> None:
    async with async_session_maker() as db:
        check = await db.get(StoreCheck, check_id)
        if check is None or check.started_at != token:
            return
        path = photo_path(check.user_id, check.photo)
        endpoints = await db.scalar(
            select(UserPreference.ai_endpoints).where(UserPreference.user_id == check.user_id)
        )
        occasions = list(
            await db.scalars(
                select(OccasionRule.key)
                .where(OccasionRule.is_active)
                .order_by(OccasionRule.position)
            )
        )

    tags = error = None
    try:
        tags = await asyncio.wait_for(read_photo(path, endpoints, occasions), TIME_LIMIT_S)
    except Exception as e:
        logger.warning("In-store photo not read: %s", loggable(e, PRIVACY))
        failure = _failure_code(e)
        error = {"code": failure["error_code"], "params": failure["error_params"]}

    async with async_session_maker() as db:
        check = await db.get(StoreCheck, check_id, with_for_update=True)
        # Gone, read again, or answered by the user in the meantime.
        if check is None or check.started_at != token:
            return
        user = await db.get(User, check.user_id)
        if tags is not None:
            check.tags = await _from_ai(db, user, tags)
            check.engine = "local"
        if tags is not None and is_complete(tags):
            await judge(db, user, check)
        else:
            check.status = "needs_tags"
            check.started_at = None
            check.error = error or {"code": "AI_RESPONSE_UNUSABLE", "params": {}}
        await db.commit()


async def buy(
    db: AsyncSession, user: User, check: StoreCheck, image_paths: dict[str, str]
) -> ClothingItem:
    """Put the checked item into the wardrobe, with the tags it was judged by."""
    tags = check.tags
    items = ItemService(db)
    item = await items.create(
        user_id=user.id,
        item_data=ItemCreate(
            purchase_date=get_user_today(user),
            purchase_price=check.price,
            **{n: tags[n] for n in ("type", "subtype", "category", "primary_color", "care")},
            colors=tags["colors"] or None,
            occasions=tags["occasions"] or [],
        ),
        image_paths=image_paths,
    )
    for name in ("color_details", "pattern", "material", "style", "formality", "season"):
        setattr(item, name, tags[name])
    item.tags = {**(tags["tags"] or {}), **({"size": check.size} if check.size else {})}
    item.status = ItemStatus.ready
    item.ai_processed = check.engine != "rules"
    item.tagging_status = TaggingStatus.tagged
    item.tagged_by = TaggedBy.manual if check.engine == "rules" else TaggedBy.auto
    item.tagged_at = datetime.now(UTC)
    check.item_id = item.id
    check.outcome, check.outcome_reason, check.outcome_note = "bought", None, None
    await db.flush()
    return item
