"""FORK (spec §2, §5): tomorrow's scheduled outfit is made in the evening, while the Mac is likely
awake, so that the morning push only has to send it.

From START the job waits for the AI every 15 minutes. At LAST it makes the outfit with the rules
alone. If that fails too, the morning job makes one as before.

Without tomorrow's forecast it does not guess: tonight's weather is the night temperature, colder
than the day. It tries again until LAST, then leaves the outfit to the morning job.
"""

import logging
from datetime import UTC, date, datetime, time, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.outfit import Outfit, OutfitSource, OutfitStatus, TimeOfDay
from app.models.schedule import Schedule
from app.models.user import User
from app.services.outfit_engine.rerank import ai_awake
from app.services.recommendation_service import InsufficientWardrobeError, RecommendationService
from app.services.weather_service import WeatherService
from app.utils.redis_lock import distributed_lock
from app.utils.timezone import get_user_timezone
from app.workers.db import get_db_session

logger = logging.getLogger(__name__)

START = time(22, 0)
LAST = time(23, 45)
MARK = "pregenerated"


class NoForecastError(Exception):
    """Tomorrow's forecast could not be fetched."""


async def pregenerated_outfit(
    db: AsyncSession, user_id: UUID, occasion: str, day: date
) -> Outfit | None:
    """The outfit made the evening before, unless the user turned it down."""
    result = await db.execute(
        select(Outfit)
        .where(
            Outfit.user_id == user_id,
            Outfit.source == OutfitSource.scheduled,
            Outfit.occasion == occasion,
            Outfit.scheduled_for == day,
            Outfit.status.in_([OutfitStatus.pending, OutfitStatus.sent, OutfitStatus.accepted]),
            Outfit.ai_raw_response[MARK].astext == "true",
        )
        .order_by(Outfit.created_at.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def pregenerate_outfits(ctx: dict) -> dict:
    try:
        async with distributed_lock("pregenerate-cron", timeout=1800, blocking_timeout=0):
            return await run(ctx, datetime.now(UTC))
    except TimeoutError:
        logger.debug("Skipping pre-generation, another worker holds the lock")
        return {"made": 0, "skipped": "lock_held"}


async def run(ctx: dict, now: datetime) -> dict:
    db = get_db_session(ctx)
    made = waiting = failed = 0
    try:
        result = await db.execute(
            select(Schedule.id, Schedule.user_id, Schedule.occasion, Schedule.day_of_week).where(
                Schedule.enabled.is_(True), Schedule.notify_day_before.is_(False)
            )
        )
        # Plain values, because a rollback after a failure expires every loaded object.
        for schedule_id, user_id, occasion, day_of_week in result.all():
            user = await _active_user(db, user_id)
            if user is None:
                continue
            local = now.astimezone(get_user_timezone(user))
            tomorrow = local.date() + timedelta(days=1)
            if (
                local.time() < START
                or day_of_week != tomorrow.weekday()
                or await pregenerated_outfit(db, user_id, occasion, tomorrow)
            ):
                continue
            if local.time() < LAST and not await ai_awake(user):
                waiting += 1
                continue
            try:
                await _make(db, user, occasion, tomorrow)
                await db.commit()
                made += 1
            except NoForecastError as e:
                await db.rollback()
                if local.time() < LAST:
                    waiting += 1
                else:
                    failed += 1
                    logger.warning(f"No forecast for schedule {schedule_id}, left for morning: {e}")
            except (ValueError, InsufficientWardrobeError) as e:
                await db.rollback()
                failed += 1
                logger.warning(f"No outfit for schedule {schedule_id} tomorrow: {e}")
            except Exception:
                await db.rollback()
                failed += 1
                logger.exception(f"Pre-generating for schedule {schedule_id} failed")
        return {"made": made, "waiting": waiting, "failed": failed}
    finally:
        await db.close()


async def _active_user(db: AsyncSession, user_id: UUID) -> User | None:
    result = await db.execute(
        select(User)
        .options(selectinload(User.preferences))
        .where(User.id == user_id, User.is_active.is_(True))
        .execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()


async def _make(db: AsyncSession, user: User, occasion: str, day: date) -> Outfit:
    weather = None
    if user.location_lat is not None and user.location_lon is not None:
        try:
            weather = await WeatherService().get_tomorrow_weather(
                user.location_lat, user.location_lon
            )
        except Exception as e:
            raise NoForecastError(str(e)) from e
    outfit = await RecommendationService(db).generate_recommendation(
        user=user,
        occasion=occasion,
        source=OutfitSource.scheduled,
        weather_override=weather,
        time_of_day=TimeOfDay.full_day,
        single_outfit=True,
        scheduled_date=day,
    )
    outfit.ai_raw_response = {**(outfit.ai_raw_response or {}), MARK: True}
    return outfit
