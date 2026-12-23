"""FORK: "See it on me" (spec §13 phase 6). Privacy class `personal`: the Mac or nothing.

The body photo is sent only to TRYON_BASE_URL, which must be a local address. There is no
other try-on service and no cloud fallback. One pass per garment: top, then bottom, then layers.
"""

import asyncio
import hashlib
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID

import httpx
from sqlalchemy import func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.body import BodyProfile
from app.models.item import ClothingItem, ItemStatus
from app.models.store_check import StoreCheck
from app.models.tryon import TryOnRender
from app.services.ai_privacy import PrivacyClass, PrivacyError, client_options, is_local_url
from app.services.image_service import ImageService
from app.services.outfit_engine.colors import harmony
from app.services.outfit_engine.context import load_rules, role_of
from app.services.private_photos import photo_path
from app.utils.errors import Coded, CodedValueError
from app.utils.garment_vocabulary import ITEM_ROLE

logger = logging.getLogger(__name__)

# What the Mac is told each garment is, in the order they go on. Everything else is not shown.
KIND_OF_ROLE = {
    "full_body": "full",
    "suit": "full",
    "base_top": "top",
    "bottom": "bottom",
    "mid_layer": "outer",
    "outer_layer": "outer",
}
PASS_ORDER = ("full_body", "suit", "base_top", "bottom", "mid_layer", "outer_layer")
MAX_PASSES = 4
OPEN_STATES = ("queued", "waiting")
CLAIM = timedelta(minutes=45)
RETRY_MINUTES = (5, 10, 20, 40, 60)
HEALTH_TIMEOUT_S = 3
LOAD_ALLOWANCE_S = 120


class TryOnOfflineError(Exception):
    """The Mac is away or asleep. The render waits and is tried again."""


class TryOnError(Coded, RuntimeError):
    code = "TRYON_FAILED"


class NoBodyPhotoError(CodedValueError):
    def __init__(self) -> None:
        super().__init__("Add a full-length photo to your body profile first", code="NO_BODY_PHOTO")


@dataclass(frozen=True)
class Garment:
    ref: str  # an item id, or "check:<id>" for a store check's photo
    kind: str
    path: Path


@dataclass(frozen=True)
class Plan:
    garments: list[Garment]
    not_shown: list[str]


def plan(items: list[ClothingItem], extra: Garment | None = None) -> Plan:
    """Order the garments the way they are put on; footwear and accessories are left out."""
    image_service = ImageService()
    by_role: list[tuple[int, Garment]] = []
    not_shown: list[str] = []
    for item in items:
        role = role_of(item)
        if role not in KIND_OF_ROLE:
            not_shown.append(str(item.id))
            continue
        garment = Garment(
            str(item.id), KIND_OF_ROLE[role], image_service.get_image_path(item.image_path)
        )
        by_role.append((PASS_ORDER.index(role), garment))
    if extra is not None:
        role = next(r for r, k in KIND_OF_ROLE.items() if k == extra.kind)
        # The thing being bought replaces whatever the wardrobe had in its place.
        by_role = [(i, g) for i, g in by_role if g.kind != extra.kind]
        by_role.append((PASS_ORDER.index(role), extra))
    garments = [g for _, g in sorted(by_role, key=lambda pair: pair[0])]
    if not garments:
        raise CodedValueError(
            "Nothing in this outfit can be shown on you", code="TRYON_NOTHING_TO_SHOW"
        )
    if len(garments) > MAX_PASSES:
        raise CodedValueError("Too many layers to show at once", code="TRYON_TOO_MANY_LAYERS")
    return Plan(garments, not_shown)


def cache_key(body_photo: str, garments: list[Garment]) -> str:
    joined = "|".join([body_photo, *(f"{g.kind}:{g.ref}" for g in garments)])
    return hashlib.sha256(joined.encode()).hexdigest()


def estimate_seconds(passes: int) -> int:
    return passes * get_settings().tryon_seconds_per_garment


def service_url() -> str:
    """The Mac's address, refused unless it is local. Never anything else."""
    url = get_settings().tryon_base_url.rstrip("/")
    if not url or not is_local_url(url):
        raise PrivacyError("Try-on is personal and no local try-on service is configured")
    return url


# --- what to render ---


async def body_photo_of(db: AsyncSession, user_id: UUID) -> str:
    profile = await db.get(BodyProfile, user_id)
    if profile is None or not profile.body_photo:
        raise NoBodyPhotoError
    return profile.body_photo


async def _items(db: AsyncSession, user_id: UUID, item_ids: list[UUID]) -> list[ClothingItem]:
    found = (
        await db.scalars(
            select(ClothingItem).where(
                ClothingItem.user_id == user_id, ClothingItem.id.in_(item_ids)
            )
        )
    ).all()
    if len(found) != len(set(item_ids)):
        raise CodedValueError("Item not found", code="ITEM_NOT_FOUND")
    return list(found)


def check_garment(user_id: UUID, check: StoreCheck) -> Garment:
    role = ITEM_ROLE.get((check.tags or {}).get("type") or "")
    if role not in KIND_OF_ROLE:
        raise CodedValueError("This item can't be shown on you", code="TRYON_NOTHING_TO_SHOW")
    return Garment(f"check:{check.id}", KIND_OF_ROLE[role], photo_path(user_id, check.photo))


async def best_partners(db: AsyncSession, user_id: UUID, check: StoreCheck) -> list[ClothingItem]:
    """Wardrobe items to wear with the purchase: the colour-wise best top or bottom (or both)."""
    from app.services.store_check.service import _virtual

    kind = check_garment(user_id, check).kind
    wanted = {"top": ("bottom",), "bottom": ("base_top",), "outer": ("base_top", "bottom")}
    roles = wanted.get(kind, ())
    if not roles:
        return []
    wardrobe = (
        await db.scalars(
            select(ClothingItem).where(
                ClothingItem.user_id == user_id,
                ClothingItem.status == ItemStatus.ready,
                ClothingItem.is_archived.is_(False),
            )
        )
    ).all()
    _, colours = await load_rules(db)
    bought = _virtual(check.tags)
    picks: list[ClothingItem] = []
    for role in roles:
        options = [item for item in wardrobe if role_of(item) == role]
        if options:
            picks.append(
                max(
                    options,
                    key=lambda item: (
                        harmony([bought, *picks, item], colours),
                        -(item.wear_count or 0),
                    ),
                )
            )
    return picks


async def _resolve(
    db: AsyncSession, user_id: UUID, item_ids: list[UUID], check: StoreCheck | None
) -> tuple[str, Plan, str]:
    """The body photo, the passes and the look's key for a request."""
    body_photo = await body_photo_of(db, user_id)
    extra = check_garment(user_id, check) if check is not None else None
    items = await _items(db, user_id, item_ids) if item_ids else []
    if check is not None and not item_ids:
        items = await best_partners(db, user_id, check)
    the_plan = plan(items, extra)
    return body_photo, the_plan, cache_key(body_photo, the_plan.garments)


async def _by_key(db: AsyncSession, user_id: UUID, key: str) -> TryOnRender | None:
    return await db.scalar(
        select(TryOnRender).where(TryOnRender.user_id == user_id, TryOnRender.cache_key == key)
    )


async def _next_number(db: AsyncSession, user_id: UUID) -> int:
    highest = await db.scalar(
        select(func.max(TryOnRender.number)).where(TryOnRender.user_id == user_id)
    )
    return (highest or 0) + 1


async def request(
    db: AsyncSession,
    user_id: UUID,
    item_ids: list[UUID],
    check: StoreCheck | None = None,
    occasion: str | None = None,
) -> tuple[TryOnRender, bool]:
    """The render for this look, made if new. Returns it and whether a job has to run."""
    body_photo, the_plan, key = await _resolve(db, user_id, item_ids, check)
    render = await _by_key(db, user_id, key)
    if render is not None:
        # The shoes and accessories it was last asked with, for wearing it from My looks
        render.not_shown = the_plan.not_shown
        render.occasion = render.occasion or occasion
        if render.status != "failed":
            await db.flush()
            return render, False
    if render is None:
        render = TryOnRender(
            id=uuid.uuid4(),
            user_id=user_id,
            number=await _next_number(db, user_id),
            body_photo=body_photo,
            garments=[g.ref for g in the_plan.garments],
            cache_key=key,
            not_shown=the_plan.not_shown,
            occasion=occasion,
        )
        db.add(render)
    render.status = "queued"
    render.error_code = None
    render.attempts = 0
    render.next_try_at = datetime.now(UTC)
    await db.flush()
    return render, True


async def find(db: AsyncSession, user_id: UUID, item_ids: list[UUID]) -> TryOnRender | None:
    """The saved look for these items, if there is one. Never starts a render."""
    try:
        _, _, key = await _resolve(db, user_id, item_ids, None)
    except ValueError:  # no body photo, nothing to show, an unknown item
        return None
    return await _by_key(db, user_id, key)


async def looks(db: AsyncSession, user_id: UUID) -> list[TryOnRender]:
    """Every finished look, newest first."""
    return list(
        await db.scalars(
            select(TryOnRender)
            .where(TryOnRender.user_id == user_id, TryOnRender.status == "done")
            .order_by(TryOnRender.number.desc())
        )
    )


async def delete(db: AsyncSession, render: TryOnRender) -> None:
    """Only when the user asks: the look and its picture."""
    if render.image_path:
        ImageService().delete_images({"tryon": render.image_path})
    await db.delete(render)


# --- the job ---


async def _garments_of(db: AsyncSession, render: TryOnRender) -> list[Garment]:
    """The render's garments again, from the ids it was made with."""
    image_service = ImageService()
    garments: list[Garment] = []
    for ref in render.garments:
        if ref.startswith("check:"):
            check = await db.get(StoreCheck, UUID(ref.removeprefix("check:")))
            if check is None or check.user_id != render.user_id:
                raise TryOnError("The store check is gone", code="TRYON_GARMENT_GONE")
            garments.append(check_garment(render.user_id, check))
            continue
        item = await db.get(ClothingItem, UUID(ref))
        if item is None or item.user_id != render.user_id or role_of(item) not in KIND_OF_ROLE:
            raise TryOnError("An item is gone", code="TRYON_GARMENT_GONE")
        kind = KIND_OF_ROLE[role_of(item)]
        garments.append(Garment(ref, kind, image_service.get_image_path(item.image_path)))
    return garments


async def is_up(url: str) -> bool:
    try:
        async with httpx.AsyncClient(
            timeout=HEALTH_TIMEOUT_S, **client_options(PrivacyClass.personal)
        ) as client:
            return (await client.get(f"{url}/health")).status_code == 200
    except httpx.HTTPError:
        return False


async def render_on_mac(url: str, person: Path, garments: list[Garment]) -> bytes:
    """One request: the Mac puts the garments on one at a time and returns a JPEG."""
    files = [("person", ("person.jpg", person.read_bytes(), "image/jpeg"))]
    files += [
        ("garments", (f"g{i}.jpg", g.path.read_bytes(), "image/jpeg"))
        for i, g in enumerate(garments)
    ]
    data = {"kinds": ",".join(g.kind for g in garments)}
    timeout = estimate_seconds(len(garments)) * 2 + LOAD_ALLOWANCE_S
    try:
        async with httpx.AsyncClient(
            timeout=timeout, **client_options(PrivacyClass.personal)
        ) as client:
            response = await client.post(f"{url}/tryon", files=files, data=data)
    except httpx.TransportError as e:
        raise TryOnOfflineError from e
    if response.status_code == 503:
        raise TryOnOfflineError
    if response.status_code != 200 or not response.headers.get("content-type", "").startswith(
        "image/"
    ):
        raise TryOnError(f"The try-on service answered {response.status_code}")
    return response.content


def _store_result(user_id: UUID, data: bytes) -> str:
    """Next to the uploads (Pratik's choice), under a name nobody can guess."""
    image_service = ImageService()
    folder = image_service._get_user_path(user_id)
    name = f"tryon-{uuid.uuid4().hex}.jpg"
    (folder / name).write_bytes(data)
    return f"{user_id}/{name}"


async def _claim(db: AsyncSession, render_id: UUID) -> datetime | None:
    now = datetime.now(UTC)
    token = now + CLAIM
    result = await db.execute(
        update(TryOnRender)
        .where(
            TryOnRender.id == render_id,
            TryOnRender.status.in_(OPEN_STATES),
            or_(TryOnRender.next_try_at.is_(None), TryOnRender.next_try_at <= now),
        )
        .values(next_try_at=token)
    )
    await db.commit()
    return token if result.rowcount else None


async def run(db: AsyncSession, render_id: UUID) -> str | None:
    """Render one look. Returns its new status, or None when there was nothing to do."""
    token = await _claim(db, render_id)
    if token is None:
        return None
    render = await db.get(TryOnRender, render_id, populate_existing=True)
    attempts = render.attempts + 1
    changes: dict = {"attempts": attempts, "next_try_at": None, "error_code": None}
    image_path = None
    try:
        url = service_url()
        if not await is_up(url):
            raise TryOnOfflineError
        garments = await _garments_of(db, render)
        person = photo_path(render.user_id, render.body_photo)
        if not person.exists():
            raise TryOnError("The body photo is gone", code="NO_BODY_PHOTO")
        data = await render_on_mac(url, person, garments)
        image_path = await asyncio.to_thread(_store_result, render.user_id, data)
        changes |= {"status": "done", "image_path": image_path, "finished_at": datetime.now(UTC)}
    except TryOnOfflineError:
        minutes = RETRY_MINUTES[min(attempts, len(RETRY_MINUTES)) - 1]
        changes |= {
            "status": "waiting",
            "next_try_at": datetime.now(UTC) + timedelta(minutes=minutes),
        }
    except (PrivacyError, TryOnError) as e:
        changes |= {"status": "failed", "error_code": e.code}
    except Exception as e:
        # Type only: the message could quote the request.
        logger.error("Try-on render failed: %s", type(e).__name__)
        changes |= {"status": "failed", "error_code": "TRYON_FAILED"}
    result = await db.execute(
        update(TryOnRender)
        .where(
            TryOnRender.id == render_id,
            TryOnRender.status.in_(OPEN_STATES),
            TryOnRender.next_try_at == token,
        )
        .values(**changes)
    )
    await db.commit()
    if not result.rowcount and image_path:
        ImageService().delete_images({"tryon": image_path})
    return changes["status"] if result.rowcount else None


async def due(db: AsyncSession) -> list[UUID]:
    return list(
        await db.scalars(
            select(TryOnRender.id)
            .where(
                TryOnRender.status.in_(OPEN_STATES),
                TryOnRender.next_try_at <= datetime.now(UTC),
            )
            .order_by(TryOnRender.next_try_at)
        )
    )
