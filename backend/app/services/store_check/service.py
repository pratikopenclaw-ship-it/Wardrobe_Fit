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

from app.config import get_settings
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
    runs_locally,
)
from app.services.ai_service import (
    AIEndpointConfig,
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

LOCAL_LIMIT_S = 45
CLOUD_LIMIT_S = 40
TOTAL_LIMIT_S = 100
# A restart of the backend loses the reader, so a check does not wait longer than this.
GIVE_UP_AFTER = timedelta(seconds=TOTAL_LIMIT_S + 20)

ITEM_COLUMNS = (
    "type", "subtype", "category", "primary_color", "colors", "color_details", "pattern",
    "material", "style", "formality", "season", "occasions", "care", "tags",
)  # fmt: skip


class NoAIError(Coded, RuntimeError):
    code = "AI_UNREACHABLE"


def cloud_endpoint() -> AIEndpointConfig | None:
    """The cloud fallback. Only this check uses it, and only for photos of the item alone."""
    settings = get_settings()
    if not settings.ollama_api_key:
        return None
    return AIEndpointConfig(
        url=settings.ai_cloud_base_url,
        vision_model=settings.ai_cloud_vision_model,
        name="cloud",
    )


async def read_photo(
    path: Path, privacy: PrivacyClass, endpoints: list[dict] | None, occasions: list[str]
) -> tuple[ClothingTags, str]:
    """The tags and who gave them, `local` or `cloud`. Incomplete tags only if nobody did better."""
    require_internal_ai("vision")
    service = AIService(endpoints=endpoints)
    service.tagging_occasions = occasions
    if privacy == PrivacyClass.garment and (cloud := cloud_endpoint()):
        service._endpoints.append(cloud)
    allowed = {
        (endpoint.url, endpoint.vision_model): endpoint
        for endpoint in endpoints_for(privacy, service._endpoints, vision=True)
    }.values()

    async def is_up(endpoint: AIEndpointConfig) -> bool:
        return not runs_locally(endpoint, vision=True) or await answers(endpoint.url)

    up = await asyncio.gather(*map(is_up, allowed))
    partial: tuple[ClothingTags, str] | None = None
    error: Exception = NoAIError("No AI answers")
    for endpoint in (e for e, ok in zip(allowed, up, strict=True) if ok):
        is_local = runs_locally(endpoint, vision=True)
        # One at a time, so it is known who answered. The call checks the privacy class again.
        service._endpoints = [endpoint]
        try:
            tags = await asyncio.wait_for(
                service.analyze_image(
                    path, locale=DEFAULT_LOCALE, privacy_class=privacy, describe=False
                ),
                LOCAL_LIMIT_S if is_local else CLOUD_LIMIT_S,
            )
        except Exception as e:
            logger.warning("In-store check via %s failed: %s", endpoint.name, loggable(e, privacy))
            error = e
            continue
        answer = (tags, "local" if is_local else "cloud")
        if is_complete(tags):
            return answer
        partial = partial or answer
    if partial:
        return partial
    raise error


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
        privacy = PrivacyClass.personal if check.shows_me else PrivacyClass.garment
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

    tags = engine = error = None
    try:
        tags, engine = await asyncio.wait_for(
            read_photo(path, privacy, endpoints, occasions), TOTAL_LIMIT_S
        )
    except Exception as e:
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
            check.engine = engine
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
    await db.flush()
    return item
