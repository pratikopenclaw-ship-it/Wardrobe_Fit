"""FORK: tomorrow's outfit is made in the evening, and the morning push sends it (spec §2)."""

import uuid
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock, patch

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification import Notification, NotificationSettings, NotificationStatus
from app.models.outfit import Outfit, OutfitSource, OutfitStatus, TimeOfDay
from app.models.schedule import Schedule
from app.models.user import User
from app.services.outfit_engine import rerank
from app.services.recommendation_service import InsufficientWardrobeError
from app.workers import pregenerate
from app.workers.notifications import process_scheduled_notification
from app.workers.worker import WorkerSettings

pytestmark = pytest.mark.asyncio

# A Monday evening in Berlin (UTC+1 in winter): 22:00 local is 21:00 UTC.
MONDAY = date(2026, 12, 21)
TUESDAY = MONDAY + timedelta(days=1)


def utc(hour: int, minute: int = 0, day: date = MONDAY) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=UTC)


@pytest_asyncio.fixture(autouse=True)
async def clean(db_session: AsyncSession):
    await db_session.execute(delete(Schedule))
    await db_session.commit()


@pytest_asyncio.fixture
async def user(db_session: AsyncSession) -> User:
    user = User(
        external_id=f"pre-{uuid.uuid4()}",
        email=f"pre-{uuid.uuid4()}@example.com",
        display_name="Evening",
        timezone="Europe/Berlin",
        is_active=True,
        onboarding_completed=True,
        location_lat=Decimal("52.52"),
        location_lon=Decimal("13.40"),
    )
    db_session.add(user)
    await db_session.commit()
    return user


def schedule_for(user: User, day: date = TUESDAY, **fields) -> Schedule:
    values = {
        "user_id": user.id,
        "day_of_week": day.weekday(),
        "notification_time": time(7, 0),
        "occasion": "office",
        "enabled": True,
        "notify_day_before": False,
    }
    return Schedule(**(values | fields))


class Evening:
    """Runs the job with a fake recommender, weather and AI."""

    def __init__(self, db: AsyncSession, user: User):
        self.db, self.user_id = db, user.id
        self.awake = True
        self.error: Exception | None = None
        self.generate = AsyncMock(side_effect=self._outfit)
        self.forecast = AsyncMock(return_value="tomorrow's forecast")

    async def _outfit(self, **kwargs) -> Outfit:
        if self.error:
            raise self.error
        outfit = Outfit(
            user_id=kwargs["user"].id,
            occasion=kwargs["occasion"],
            scheduled_for=kwargs["scheduled_date"],
            source=kwargs["source"],
            status=OutfitStatus.pending,
            ai_raw_response={"engine": "local"},
        )
        self.db.add(outfit)
        await self.db.flush()
        return outfit

    async def run(self, now: datetime) -> dict:
        recommender = MagicMock(generate_recommendation=self.generate)
        with (
            patch("app.workers.pregenerate.get_db_session", return_value=self.db),
            patch.object(self.db, "close", new_callable=AsyncMock),
            patch("app.workers.pregenerate.RecommendationService", return_value=recommender),
            patch("app.workers.pregenerate.WeatherService") as weather,
            patch("app.workers.pregenerate.ai_awake", AsyncMock(side_effect=lambda _: self.awake)),
        ):
            weather.return_value.get_tomorrow_weather = self.forecast
            return await pregenerate.run({}, now)

    async def outfits(self) -> list[Outfit]:
        result = await self.db.execute(select(Outfit).where(Outfit.user_id == self.user_id))
        return list(result.scalars().all())


@pytest_asyncio.fixture
def evening(db_session: AsyncSession, user: User) -> Evening:
    return Evening(db_session, user)


async def test_at_22_tomorrows_outfit_is_made_with_the_forecast(db_session, user, evening):
    db_session.add(schedule_for(user))
    await db_session.commit()

    assert await evening.run(utc(21)) == {"made": 1, "waiting": 0, "failed": 0}

    kwargs = evening.generate.await_args.kwargs
    assert kwargs["scheduled_date"] == TUESDAY
    assert kwargs["source"] == OutfitSource.scheduled
    assert kwargs["time_of_day"] == TimeOfDay.full_day
    assert kwargs["weather_override"] == "tomorrow's forecast"
    [outfit] = await evening.outfits()
    assert outfit.ai_raw_response == {"engine": "local", "pregenerated": True}


async def test_it_is_made_once(db_session, user, evening):
    db_session.add(schedule_for(user))
    await db_session.commit()
    await evening.run(utc(21))
    assert (await evening.run(utc(21, 15)))["made"] == 0
    assert len(await evening.outfits()) == 1


@pytest.mark.parametrize(
    "now",
    [utc(20, 45), utc(23, 0) - timedelta(days=1)],
    ids=["before-22-local", "a-day-early"],
)
async def test_nothing_happens_at_other_times(db_session, user, evening, now):
    db_session.add(schedule_for(user))
    await db_session.commit()
    assert (await evening.run(now))["made"] == 0
    evening.generate.assert_not_called()


@pytest.mark.parametrize(
    "fields",
    [{"enabled": False}, {"notify_day_before": True}],
    ids=["disabled", "day-before-schedules-make-their-own"],
)
async def test_other_schedules_are_left_alone(db_session, user, evening, fields):
    db_session.add(schedule_for(user, **fields))
    await db_session.commit()
    assert (await evening.run(utc(21)))["made"] == 0


async def test_it_waits_for_the_mac_and_then_uses_the_rules(db_session, user, evening):
    db_session.add(schedule_for(user))
    await db_session.commit()
    evening.awake = False

    assert await evening.run(utc(21)) == {"made": 0, "waiting": 1, "failed": 0}
    assert await evening.run(utc(22, 30)) == {"made": 0, "waiting": 1, "failed": 0}
    assert (await evening.run(utc(22, 45)))["made"] == 1


async def test_a_failure_is_counted_and_the_others_still_run(db_session, user, evening):
    other = User(
        external_id=f"pre-{uuid.uuid4()}",
        email=f"o-{uuid.uuid4()}@example.com",
        display_name="Other",
        timezone="Europe/Berlin",
        is_active=True,
    )
    db_session.add(other)
    await db_session.flush()
    db_session.add_all([schedule_for(user), schedule_for(other)])
    await db_session.commit()
    calls = 0

    async def first_fails(**kwargs):
        nonlocal calls
        calls += 1
        if calls == 1:
            raise InsufficientWardrobeError("too few clothes")
        return await evening._outfit(**kwargs)

    evening.generate.side_effect = first_fails
    assert await evening.run(utc(21)) == {"made": 1, "waiting": 0, "failed": 1}


async def test_without_a_forecast_it_tries_again_and_then_leaves_it_to_the_morning(
    db_session, user, evening
):
    db_session.add(schedule_for(user))
    await db_session.commit()
    evening.forecast.side_effect = RuntimeError("no network")

    # Tonight's weather would be the night temperature, so it never guesses with it.
    assert await evening.run(utc(21)) == {"made": 0, "waiting": 1, "failed": 0}
    assert await evening.run(utc(22, 45)) == {"made": 0, "waiting": 0, "failed": 1}
    evening.generate.assert_not_awaited()
    assert await evening.outfits() == []


async def test_a_forecast_that_comes_back_is_used(db_session, user, evening):
    db_session.add(schedule_for(user))
    await db_session.commit()
    evening.forecast.side_effect = [RuntimeError("no network"), "tomorrow's forecast"]

    assert (await evening.run(utc(21)))["waiting"] == 1
    assert (await evening.run(utc(21, 15)))["made"] == 1
    assert evening.generate.await_args.kwargs["weather_override"] == "tomorrow's forecast"


async def test_without_a_location_the_recommender_decides(db_session, user, evening):
    user.location_lat = user.location_lon = None
    db_session.add(schedule_for(user))
    await db_session.commit()

    assert (await evening.run(utc(21)))["made"] == 1
    assert evening.generate.await_args.kwargs["weather_override"] is None
    evening.forecast.assert_not_awaited()


async def test_the_job_runs_every_quarter_hour():
    [job] = [c for c in WorkerSettings.cron_jobs if c.coroutine is pregenerate.pregenerate_outfits]
    assert job.minute == {0, 15, 30, 45}


# --- the morning push ---


@pytest_asyncio.fixture
async def ntfy(db_session: AsyncSession, user: User):
    db_session.add(
        NotificationSettings(
            user_id=user.id,
            channel="ntfy",
            enabled=True,
            config={"server": "https://ntfy.sh", "topic": "private-topic"},
        )
    )
    await db_session.commit()


async def morning(
    db: AsyncSession, schedule: Schedule, generate: AsyncMock
) -> tuple[dict, AsyncMock]:
    post = AsyncMock(
        return_value=httpx.Response(200, request=httpx.Request("POST", "https://ntfy.sh"))
    )
    with (
        patch("app.workers.notifications.get_db_session", return_value=db),
        patch.object(db, "close", new_callable=AsyncMock),
        patch(
            "app.workers.notifications.RecommendationService",
            return_value=MagicMock(generate_recommendation=generate),
        ),
        patch("app.workers.notifications.WeatherService"),
        patch.object(httpx.AsyncClient, "post", post),
    ):
        result = await process_scheduled_notification(
            {"job_try": 1, "enqueue_time": utc(6, day=TUESDAY)}, str(schedule.id)
        )
    return result, post


def made_last_night(user: User, **fields) -> Outfit:
    values = {
        "user_id": user.id,
        "occasion": "office",
        "scheduled_for": TUESDAY,
        "source": OutfitSource.scheduled,
        "status": OutfitStatus.pending,
        "ai_raw_response": {"pregenerated": True},
    } | fields
    return Outfit(**values)


async def test_the_push_sends_last_nights_outfit_without_making_one(db_session, user, ntfy):
    schedule, outfit = schedule_for(user), made_last_night(user)
    db_session.add_all([schedule, outfit])
    await db_session.commit()
    generate = AsyncMock()

    result, post = await morning(db_session, schedule, generate)

    assert result == {"status": "sent", "outfit_id": str(outfit.id)}
    generate.assert_not_called()
    assert [c.args[0] for c in post.call_args_list] == ["https://ntfy.sh/private-topic"]


async def test_it_is_not_sent_twice(db_session, user, ntfy):
    schedule, outfit = schedule_for(user), made_last_night(user)
    db_session.add_all([schedule, outfit])
    await db_session.flush()
    db_session.add(
        Notification(
            user_id=user.id,
            outfit_id=outfit.id,
            channel="ntfy",
            status=NotificationStatus.sent,
            payload={},
        )
    )
    await db_session.commit()

    result, post = await morning(db_session, schedule, AsyncMock())

    assert result["outfit_id"] == str(outfit.id)
    post.assert_not_called()


@pytest.mark.parametrize(
    "fields",
    [
        {"ai_raw_response": {"engine": "rules"}},
        {"status": OutfitStatus.rejected},
        {"occasion": "date"},
        {"scheduled_for": MONDAY},
    ],
    ids=["not-made-in-the-evening", "turned-down", "other-occasion", "other-day"],
)
async def test_otherwise_the_rules_make_one_in_the_morning(db_session, user, ntfy, fields):
    schedule, other = schedule_for(user), made_last_night(user, **fields)
    fresh = made_last_night(user, ai_raw_response=None)
    db_session.add_all([schedule, other])
    await db_session.commit()

    async def make(**kwargs):
        db_session.add(fresh)
        await db_session.flush()
        return fresh

    result, _ = await morning(db_session, schedule, AsyncMock(side_effect=make))
    assert result == {"status": "sent", "outfit_id": str(fresh.id)}


# --- is the Mac awake? ---


async def test_ai_awake_asks_the_endpoints(db_session, user, monkeypatch):
    user = await pregenerate._active_user(db_session, user.id)
    answers = AsyncMock(return_value=False)
    monkeypatch.setattr(rerank, "_answers", answers)
    assert await rerank.ai_awake(user) is False
    answers.return_value = True
    assert await rerank.ai_awake(user) is True


async def test_with_the_ai_off_there_is_nothing_to_wait_for(user, monkeypatch):
    monkeypatch.setattr(rerank, "get_settings", lambda: MagicMock(effective_ai_text_enabled=False))
    assert await rerank.ai_awake(user) is True
