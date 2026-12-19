"""FORK: measurements, photo analysis and palette (spec §6).

Everything here is `personal`: photos go to local AI only, and logs name error types, not content.
A finished analysis is a draft. Scoring reads only what the user confirmed.
"""

import asyncio
import json
import logging
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TypeVar
from uuid import UUID

import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.body import BodyProfile, BodyShapeRule, ColorPalette, ColorSeasonRule
from app.models.user import User
from app.schemas.body import BodyReading, FaceReading, ProfileValues
from app.services.ai_privacy import PrivacyClass, PrivacyError, client_options, endpoints_for
from app.services.ai_service import AIService
from app.services.private_photos import photo_path
from app.utils.errors import Coded, CodedValueError

logger = logging.getLogger(__name__)

OPEN_STATES = ("queued", "waiting")
PROBE_TIMEOUT_S = 3
# Longer than any run may take, so nobody else picks up a profile that is being analysed.
CLAIM = timedelta(minutes=15)
TIME_LIMIT_S = 540
RETRY_MINUTES = (5, 10, 20, 40, 60)

FACE_PROMPT = (
    "You assess natural colouring for clothing advice. Look only at skin, hair and eyes. "
    "Ignore clothes, background and any text in the photo.\n"
    "skin_depth: fair, light, medium, tan or deep.\n"
    "undertone: warm (golden, peach), cool (pink, blue) or neutral.\n"
    "contrast: how far apart skin and hair or eyes are: low, medium or high.\n"
    'Answer with JSON only: {"skin_depth": "...", "undertone": "...", "contrast": "..."}'
)
BODY_PROMPT = (
    "You assess body proportions for clothing advice. Compare the widths of shoulders, waist and "
    "hips. Ignore the background and any text in the photo.\n"
    "shape: inverted_triangle (shoulders much wider than the waist and hips), trapezoid "
    "(shoulders somewhat wider than the waist), rectangle (all about equal), triangle (hips wider "
    "than the shoulders) or oval (the waist is widest).\n"
    'Answer with JSON only: {"shape": "..."}'
)
RETRY = "That was not valid. Return only the JSON object, with the listed words."

Reading = TypeVar("Reading", bound=BaseModel)


class AIOfflineError(Exception):
    """The local AI does not answer right now, so the analysis is tried again later."""


class AnalysisError(Coded, RuntimeError):
    code = "AI_PROVIDER_ERROR"


def ratios(measurements: dict | None) -> dict[str, float]:
    """The ratios the shape is judged by, for whatever has been measured."""
    values = {k: v for k, v in (measurements or {}).items() if isinstance(v, int | float) and v > 0}
    pairs = {
        "chest_waist": ("chest", "waist"),
        "shoulder_waist": ("shoulder", "waist"),
        "hip_chest": ("hips", "chest"),
    }
    return {
        name: round(values[a] / values[b], 3)
        for name, (a, b) in pairs.items()
        if a in values and b in values
    }


def shape_from(known: dict[str, float], rules: list[BodyShapeRule]) -> str | None:
    """The first rule that holds. Needs chest, waist and hips; the shoulders only sharpen it."""
    if "chest_waist" not in known or "hip_chest" not in known:
        return None

    def holds(rule: BodyShapeRule) -> bool:
        lows = {
            "chest_waist": rule.chest_waist_min,
            "shoulder_waist": rule.shoulder_waist_min,
            "hip_chest": rule.hip_chest_min,
        }
        if rule.chest_waist_max is not None and known["chest_waist"] > rule.chest_waist_max:
            return False
        return all(low is None or known.get(name, 0) >= low for name, low in lows.items())

    return next((rule.shape for rule in rules if holds(rule)), None)


def season_from(
    rules: list[ColorSeasonRule], undertone: str | None, contrast: str | None, depth: str | None
) -> str | None:
    if not (undertone and contrast and depth):
        return None
    return next(
        (
            rule.season
            for rule in rules
            if rule.undertone == undertone
            and rule.contrast in (None, contrast)
            and (not rule.depths or depth in rule.depths)
        ),
        None,
    )


async def measured_shape(db: AsyncSession, measurements: dict | None) -> str | None:
    rules = await db.scalars(select(BodyShapeRule).order_by(BodyShapeRule.position))
    return shape_from(ratios(measurements), list(rules))


async def palette_for(
    db: AsyncSession, undertone: str | None, contrast: str | None, depth: str | None
) -> ColorPalette | None:
    rules = await db.scalars(select(ColorSeasonRule).order_by(ColorSeasonRule.position))
    season = season_from(list(rules), undertone, contrast, depth)
    return await db.get(ColorPalette, season) if season else None


async def get_profile(db: AsyncSession, user_id: UUID) -> BodyProfile:
    """The user's profile, added to the session when there is none yet."""
    profile = await db.get(BodyProfile, user_id)
    if profile is None:
        profile = BodyProfile(
            user_id=user_id, best_colors=[], avoid_colors=[], status="idle", attempts=0
        )
        db.add(profile)
    return profile


def values_of(profile: BodyProfile) -> ProfileValues:
    return ProfileValues(**{name: getattr(profile, name) for name in ProfileValues.model_fields})


def stop_analysis(profile: BodyProfile) -> None:
    """A running job notices that its claim is gone and drops its result."""
    profile.status = "idle"
    profile.error_code = None
    profile.attempts = 0
    profile.next_try_at = None


async def confirm(db: AsyncSession, profile: BodyProfile, values: ProfileValues) -> None:
    for name, value in values.model_dump().items():
        setattr(profile, name, value)
    palette = await palette_for(db, values.undertone, values.contrast, values.skin_depth)
    profile.season = palette.season if palette else None
    profile.confirmed_at = datetime.now(UTC)
    profile.draft = None
    stop_analysis(profile)


async def request_analysis(db: AsyncSession, user: User, profile: BodyProfile) -> bool:
    """Queue the photos, or finish right away when the measurements say it all.

    Returns whether a job is needed. Raises when there is nothing to go on.
    """
    shape = await measured_shape(db, user.body_measurements)
    if not (profile.face_photo or profile.body_photo or shape):
        raise CodedValueError(
            "Add a photo, or your chest, waist and hips", code="NOTHING_TO_ANALYSE"
        )
    stop_analysis(profile)
    if not needs_ai(profile, shape):
        profile.draft = (values_of(profile).model_copy(update={"shape": shape})).model_dump()
        profile.status = "done"
        return False
    profile.status = "queued"
    profile.next_try_at = datetime.now(UTC)
    return True


def needs_ai(profile: BodyProfile, shape: str | None) -> bool:
    return bool(profile.face_photo or (profile.body_photo and not shape))


# --- the job ---


async def _answers(url: str) -> bool:
    try:
        async with httpx.AsyncClient(
            timeout=PROBE_TIMEOUT_S, **client_options(PrivacyClass.personal)
        ) as client:
            return (await client.get(f"{url}/models")).status_code < 500
    except httpx.HTTPError:
        return False


async def local_service(user: User) -> AIService:
    """An AI client that holds only local endpoints that answer."""
    preferences = user.preferences
    service = AIService(endpoints=preferences.ai_endpoints if preferences else None)
    endpoints = endpoints_for(PrivacyClass.personal, service._endpoints, vision=True)
    up = await asyncio.gather(*(_answers(endpoint.url) for endpoint in endpoints))
    service._endpoints = [endpoint for endpoint, ok in zip(endpoints, up, strict=True) if ok]
    if not service._endpoints:
        raise AIOfflineError
    return service


def parse_reading(content: str, schema: type[Reading]) -> Reading | None:
    match = re.search(r"\{.*\}", content, re.DOTALL)
    if not match:
        return None
    try:
        return schema.model_validate(json.loads(match.group()))
    except (json.JSONDecodeError, ValidationError):
        return None


async def read_photo(service: AIService, path: Path, prompt: str, schema: type[Reading]) -> Reading:
    image = await asyncio.to_thread(service._preprocess_image, path)
    photo = {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image}"}}
    for instructions in (prompt, f"{prompt}\n\n{RETRY}"):
        content, error, _ = await service._call_with_fallback(
            [
                {"role": "system", "content": instructions},
                {"role": "user", "content": [photo]},
            ],
            "body profile",
            privacy_class=PrivacyClass.personal,
        )
        if isinstance(error, httpx.TransportError):
            raise AIOfflineError
        if content is None:
            raise AnalysisError("The local AI answered with an error")
        reading = parse_reading(content, schema)
        if reading is not None:
            return reading
    raise AnalysisError("The answer was unreadable twice", code="AI_RESPONSE_UNUSABLE")


async def analyse(db: AsyncSession, user: User, profile: BodyProfile) -> ProfileValues:
    """The draft: what was read from the photos, on top of what is there already."""
    found: dict = {}
    shape = await measured_shape(db, user.body_measurements)
    if shape:
        found["shape"] = shape
    if needs_ai(profile, shape):
        service = await local_service(user)
        if not shape and profile.body_photo:
            path = photo_path(user.id, profile.body_photo)
            found["shape"] = (await read_photo(service, path, BODY_PROMPT, BodyReading)).shape
        if profile.face_photo:
            path = photo_path(user.id, profile.face_photo)
            face = await read_photo(service, path, FACE_PROMPT, FaceReading)
            found |= face.model_dump()
            palette = await palette_for(db, face.undertone, face.contrast, face.skin_depth)
            if palette:
                found["best_colors"] = palette.best_colors
                found["avoid_colors"] = palette.avoid_colors
    return ProfileValues(**(values_of(profile).model_dump() | found))


async def _claim(db: AsyncSession, user_id: UUID) -> datetime | None:
    """Take the profile if its time has come. The new `next_try_at` proves the claim later."""
    now = datetime.now(UTC)
    token = now + CLAIM
    result = await db.execute(
        update(BodyProfile)
        .where(
            BodyProfile.user_id == user_id,
            BodyProfile.status.in_(OPEN_STATES),
            or_(BodyProfile.next_try_at.is_(None), BodyProfile.next_try_at <= now),
        )
        .values(next_try_at=token)
    )
    await db.commit()
    return token if result.rowcount else None


async def run_analysis(db: AsyncSession, user_id: UUID) -> str | None:
    """Analyse one profile. Returns its new status, or None when there was nothing to do."""
    token = await _claim(db, user_id)
    if token is None:
        return None
    user = await db.scalar(
        select(User).where(User.id == user_id).options(selectinload(User.preferences))
    )
    profile = await db.get(BodyProfile, user_id, populate_existing=True)
    attempts = profile.attempts + 1
    changes: dict = {"attempts": attempts, "next_try_at": None, "error_code": None}
    try:
        draft = await asyncio.wait_for(analyse(db, user, profile), TIME_LIMIT_S)
        changes |= {"status": "done", "draft": draft.model_dump()}
    except (AIOfflineError, TimeoutError):
        minutes = RETRY_MINUTES[min(attempts, len(RETRY_MINUTES)) - 1]
        changes |= {
            "status": "waiting",
            "next_try_at": datetime.now(UTC) + timedelta(minutes=minutes),
        }
    except (PrivacyError, AnalysisError) as e:
        changes |= {"status": "failed", "error_code": e.code}
    except Exception as e:
        # Type only: the message could quote the request.
        logger.error("Body profile analysis failed: %s", type(e).__name__)
        changes |= {"status": "failed", "error_code": "AI_ANALYSIS_FAILED"}
    result = await db.execute(
        update(BodyProfile)
        .where(
            BodyProfile.user_id == user_id,
            BodyProfile.status.in_(OPEN_STATES),
            BodyProfile.next_try_at == token,
        )
        .values(**changes)
    )
    await db.commit()
    # No row: a photo changed, or the user confirmed or started over in the meantime.
    return changes["status"] if result.rowcount else None


async def due_profiles(db: AsyncSession) -> list[UUID]:
    due = await db.scalars(
        select(BodyProfile.user_id).where(
            BodyProfile.status.in_(OPEN_STATES), BodyProfile.next_try_at <= datetime.now(UTC)
        )
    )
    return list(due)
