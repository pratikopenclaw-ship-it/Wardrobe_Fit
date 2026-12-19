"""The Phase 2 engine migration: past rejections are carried over."""

from uuid import uuid4

import pytest
from sqlalchemy import select, text

from app.models.item import ClothingItem, ItemStatus
from app.models.outfit import Outfit, OutfitItem, OutfitStatus
from app.models.wardrobe import OccasionRule, RejectedCombination, ScoringWeight
from tests.migration_helpers import migration_downgrade


@pytest.mark.asyncio
async def test_past_rejections_are_carried_over_without_accessories(db_session, test_user):
    user_id = test_user.id
    items = [
        ClothingItem(
            user_id=user_id, type=kind, image_path=f"{uuid4()}.jpg", status=ItemStatus.ready
        )
        for kind in ("shirt", "jeans", "sneakers", "belt")
    ]
    db_session.add_all(items)
    await db_session.flush()
    outfits = {}
    for state in (OutfitStatus.rejected, OutfitStatus.accepted):
        outfit = outfits[state] = Outfit(user_id=user_id, occasion="office", status=state)
        db_session.add(outfit)
        await db_session.flush()
        db_session.add_all(
            OutfitItem(outfit_id=outfit.id, item_id=item.id, position=n)
            for n, item in enumerate(items)
        )
    expected = sorted(item.id for item in items[:3])
    rejected_id = outfits[OutfitStatus.rejected].id

    async with migration_downgrade(db_session, "f0a1b2c3d4e5"):
        tables = await db_session.scalar(text("SELECT to_regclass('rejected_combinations')"))
        assert tables is None

    db_session.expire_all()
    rows = (
        await db_session.scalars(
            select(RejectedCombination).where(RejectedCombination.user_id == user_id)
        )
    ).all()
    assert [(row.outfit_id, row.item_ids, row.occasion) for row in rows] == [
        (rejected_id, expected, "office")
    ]
    days = dict(
        (await db_session.execute(select(OccasionRule.key, OccasionRule.top_repeat_days))).all()
    )
    assert days.pop("office") == 7
    assert set(days.values()) == {0}
    assert await db_session.get(ScoringWeight, "harmony")
