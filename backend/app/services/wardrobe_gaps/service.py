"""Loads the wardrobe and the rules, and works out the report. Writes nothing and calls no AI."""

import asyncio
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.body import BodyProfile
from app.models.item import ClothingItem, ItemStatus
from app.models.shopping import Essential, PaletteCategory, ReuseSnooze
from app.models.user import User
from app.models.wardrobe import OccasionRule
from app.services.outfit_engine.colors import ColorRules
from app.services.outfit_engine.context import Occasion, load_rules
from app.services.wardrobe_gaps.coverage import Coverage, makes_outfits
from app.services.wardrobe_gaps.gaps import Gap, find_gaps
from app.services.wardrobe_gaps.reuse import Candidate, find_candidates
from app.services.wash_rules import LIFECYCLE_STATUSES


@dataclass
class Analysis:
    items: list[ClothingItem]
    coverage: Coverage
    gaps: list[Gap]
    limits: dict[str, float]
    best_colors: list[dict]
    avoid_colors: list[dict]
    essentials: list[Essential]
    categories: list[PaletteCategory]
    colors: ColorRules

    @property
    def has_palette(self) -> bool:
        return bool(self.best_colors)

    async def candidates(self, db: AsyncSession, today: date) -> list[Candidate]:
        snoozed = await db.scalars(select(ReuseSnooze.item_id).where(ReuseSnooze.until > today))
        return await asyncio.to_thread(
            find_candidates,
            self.coverage,
            self.gaps,
            self.limits,
            today,
            set(snoozed),
            self.avoid_colors,
        )


async def analyse(db: AsyncSession, user: User) -> Analysis:
    items = list(
        await db.scalars(
            select(ClothingItem)
            .where(
                ClothingItem.user_id == user.id,
                ClothingItem.status == ItemStatus.ready,
                ClothingItem.is_archived.is_(False),
                ClothingItem.wardrobe_status.not_in([s.value for s in LIFECYCLE_STATUSES]),
            )
            .options(selectinload(ClothingItem.additional_images))
            .order_by(ClothingItem.created_at, ClothingItem.id)
        )
    )
    occasions = [
        Occasion.from_rule(rule)
        for rule in await db.scalars(
            select(OccasionRule).where(OccasionRule.is_active).order_by(OccasionRule.position)
        )
    ]
    essentials = list(
        await db.scalars(select(Essential).where(Essential.is_active).order_by(Essential.position))
    )
    categories = list(await db.scalars(select(PaletteCategory).order_by(PaletteCategory.position)))
    limits, colors = await load_rules(db)
    profile = await db.get(BodyProfile, user.id)
    confirmed = profile is not None and profile.confirmed_at is not None
    best = list(profile.best_colors) if confirmed else []
    avoid = list(profile.avoid_colors) if confirmed else []

    def work() -> tuple[Coverage, list[Gap]]:
        coverage = Coverage(items, occasions, colors, limits["min_harmony"])
        accessories = [item for item in items if not makes_outfits(item)]
        return coverage, find_gaps(coverage, essentials, categories, best, avoid, accessories)

    # A big wardrobe takes a second or two, and the API has one event loop.
    coverage, gaps = await asyncio.to_thread(work)
    return Analysis(items, coverage, gaps, limits, best, avoid, essentials, categories, colors)
