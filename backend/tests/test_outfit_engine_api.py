"""The outfit engine through the API, with a real database (spec §5)."""

import asyncio
import json
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.config import get_settings
from app.models.item import ClothingItem, ItemStatus
from app.models.outfit import Outfit, OutfitSource
from app.models.wardrobe import RejectedCombination
from app.services.ai_service import AIService
from app.services.outfit_engine import rerank as rerank_module
from app.services.recommendation_service import RecommendationService
from app.utils.timezone import get_user_today
from tests.test_outfit_engine import weather

pytestmark = pytest.mark.usefixtures("outfit_engine")

URL = "/api/v1/outfits"
MILD = {"temperature": 18, "condition": "cloudy"}


@pytest.fixture(autouse=True)
def ai(monkeypatch):
    """No test may reach a real model. `up` decides whether the fake one answers."""
    fake = SimpleNamespace(up=False, text=AsyncMock())

    async def answers(endpoint):
        return fake.up

    monkeypatch.setattr(rerank_module, "_answers", answers)
    monkeypatch.setattr(AIService, "generate_text", fake.text)
    monkeypatch.setattr(get_settings(), "ai_base_url", "http://192.168.2.111:11434/v1")
    monkeypatch.setattr(get_settings(), "ai_text_model", "m")
    return fake


def _reply(content) -> SimpleNamespace:
    text = content if isinstance(content, str) else json.dumps(content)
    return SimpleNamespace(content=text, model="m", endpoint="default")


@pytest.fixture
async def wardrobe(db_session, test_user):
    async def add(*pieces, **extra) -> list[ClothingItem]:
        items = [
            ClothingItem(
                user_id=test_user.id,
                type=kind,
                primary_color=color,
                colors=[color],
                formality="smart-casual",
                image_path=f"test/{uuid4()}.jpg",
                status=ItemStatus.ready,
                **extra,
            )
            for kind, color in pieces
        ]
        db_session.add_all(items)
        await db_session.commit()
        return items

    return add


BASICS = (("shirt", "white"), ("pants", "gray"), ("shoes", "brown"))


@pytest.fixture
def suggest(client, auth_headers):
    async def call(occasion="office", path="suggest-options", **body):
        return await client.post(
            f"{URL}/{path}",
            json={"occasion": occasion, "weather_override": MILD, **body},
            headers=auth_headers,
        )

    return call


def _ids(outfit: dict) -> set[str]:
    return {item["id"] for item in outfit["items"]}


async def test_three_options_without_any_ai(suggest, wardrobe, ai):
    await wardrobe(*BASICS, ("shirt", "pink"), ("shirt", "light-blue"), ("belt", "brown"))
    response = await suggest()
    assert response.status_code == 200, response.text
    outfits = response.json()
    assert len(outfits) == 3
    for outfit in outfits:
        assert outfit["engine"] == "rules"
        assert outfit["limits"] == []
        assert outfit["highlights"]
        assert {item["type"] for item in outfit["items"]} == {"shirt", "pants", "shoes", "belt"}
    ai.text.assert_not_called()


async def test_it_works_with_internal_ai_switched_off(suggest, wardrobe, ai, monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_internal_enabled", False)
    ai.up = True
    await wardrobe(*BASICS)
    response = await suggest(path="suggest")
    assert response.status_code == 200, response.text
    assert response.json()["engine"] == "rules"
    ai.text.assert_not_called()


async def test_fewer_options_say_why(suggest, wardrobe):
    await wardrobe(*BASICS)
    (outfit,) = (await suggest()).json()
    assert outfit["limits"] == ["wardrobe"]


async def test_the_llm_reorders_and_explains(suggest, wardrobe, ai, test_user, db_session):
    test_user.body_measurements = {"waist": 84, "chest": 101}
    await db_session.commit()
    await wardrobe(*BASICS, ("shirt", "pink"))
    by_rules = (await suggest()).json()
    ai.up = True
    ai.text.return_value = _reply({"ranking": [{"option": 2, "why": "Soft and calm."}]})
    outfits = (await suggest()).json()
    assert [o["engine"] for o in outfits] == ["local", "local"]
    assert outfits[0]["highlights"][0] == "Soft and calm."
    assert _ids(outfits[0]) == _ids(by_rules[1])
    assert _ids(outfits[1]) == _ids(by_rules[0])

    call = ai.text.call_args
    assert call.kwargs["privacy_class"] == "garment"
    prompt = call.args[0]
    assert "white shirt" in prompt
    for private in ("84", "101", "waist", "chest", "body", "undertone"):
        assert private not in prompt


async def test_one_bad_answer_is_retried(suggest, wardrobe, ai):
    ai.up = True
    ai.text.side_effect = [_reply("hm"), _reply({"ranking": [{"option": 1, "why": "Nice."}]})]
    await wardrobe(*BASICS)
    (outfit,) = (await suggest()).json()
    assert outfit["engine"] == "local"
    assert ai.text.await_count == 2


@pytest.mark.parametrize("failure", ["rubbish", "error", "slow"])
async def test_a_failing_llm_falls_back_to_the_rules(suggest, wardrobe, ai, failure, monkeypatch):
    ai.up = True
    if failure == "rubbish":
        ai.text.return_value = _reply("I like them all")
    elif failure == "error":
        ai.text.side_effect = RuntimeError("boom")
    else:
        monkeypatch.setattr(rerank_module, "TIME_LIMIT_S", 0.05)

        async def slow(*args, **kwargs):
            await asyncio.sleep(5)

        monkeypatch.setattr(AIService, "generate_text", slow)
    await wardrobe(*BASICS)
    response = await suggest()
    assert response.status_code == 200, response.text
    assert response.json()[0]["engine"] == "rules"


async def test_a_rejected_combination_outlives_its_outfit(
    suggest, wardrobe, client, auth_headers, db_session, test_user
):
    mine = select(RejectedCombination).where(RejectedCombination.user_id == test_user.id)
    await wardrobe(*BASICS, ("belt", "brown"))
    (outfit,) = (await suggest()).json()
    rejected = await client.post(f"{URL}/{outfit['id']}/reject", headers=auth_headers)
    assert rejected.status_code == 200, rejected.text
    deleted = await client.delete(f"{URL}/{outfit['id']}", headers=auth_headers)
    assert deleted.status_code == 204
    for occasion in ("office", "date"):
        response = await suggest(occasion)
        assert response.status_code == 400
        assert response.json()["error_code"] == "NO_OUTFIT_LEFT"
    row = await db_session.scalar(mine)
    assert len(row.item_ids) == 3  # not the belt


async def test_rejecting_keeps_the_single_items_available(suggest, wardrobe, client, auth_headers):
    shirt, *_ = await wardrobe(*BASICS, ("pants", "navy"))
    first = (await suggest()).json()[0]
    await client.post(f"{URL}/{first['id']}/reject", headers=auth_headers)
    outfits = (await suggest()).json()
    assert outfits
    assert all(str(shirt.id) in _ids(outfit) for outfit in outfits)
    assert _ids(first) not in [_ids(outfit) for outfit in outfits]


async def test_feedback_rejects_and_accepting_takes_it_back(
    suggest, wardrobe, client, auth_headers, db_session, test_user
):
    mine = select(RejectedCombination).where(RejectedCombination.user_id == test_user.id)
    await wardrobe(*BASICS)
    (outfit,) = (await suggest()).json()
    path = f"{URL}/{outfit['id']}/feedback"
    for accepted, rows in ((False, 1), (False, 1), (True, 0)):
        response = await client.post(path, json={"accepted": accepted}, headers=auth_headers)
        assert response.status_code == 200, response.text
        assert len((await db_session.scalars(mine)).all()) == rows


async def test_undo_brings_the_outfit_back(suggest, wardrobe, client, auth_headers):
    await wardrobe(*BASICS)
    (outfit,) = (await suggest()).json()
    await client.post(f"{URL}/{outfit['id']}/reject", headers=auth_headers)
    undone = await client.delete(f"{URL}/{outfit['id']}/rejection", headers=auth_headers)
    assert undone.json()["status"] == "pending"
    assert _ids((await suggest()).json()[0]) == _ids(outfit)


async def test_wearing_blocks_the_top_for_the_office_only(suggest, wardrobe, client, auth_headers):
    shirt, *_ = await wardrobe(*BASICS, ("pants", "navy"), ("shirt", "pink"))
    outfit = (await suggest(path="suggest", include_items=[str(shirt.id)])).json()
    worn = await client.post(
        f"{URL}/{outfit['id']}/feedback",
        json={"accepted": True, "worn": True},
        headers=auth_headers,
    )
    assert worn.status_code == 200, worn.text
    office = (await suggest()).json()
    assert all(str(shirt.id) not in _ids(o) for o in office)
    assert any(str(shirt.id) in _ids(o) for o in (await suggest("date")).json())


async def test_swap_replaces_one_item_and_moves_on(suggest, wardrobe, client, auth_headers):
    shirts = {str(i.id) for i in await wardrobe(*[("shirt", c) for c in ("white", "pink", "navy")])}
    await wardrobe(*BASICS[1:], ("belt", "brown"))
    outfit = (await suggest(path="suggest")).json()
    path = f"{URL}/{outfit['id']}/swap"
    (shirt,) = _ids(outfit) & shirts
    tried = [shirt]
    for _ in range(2):
        response = await client.post(
            path, json={"item_id": tried[-1], "exclude_items": tried}, headers=auth_headers
        )
        assert response.status_code == 200, response.text
        swapped = response.json()
        assert swapped["id"] == outfit["id"]
        assert _ids(swapped) - shirts == _ids(outfit) - shirts
        (now,) = _ids(swapped) & shirts
        assert now not in tried
        tried.append(now)
    response = await client.post(
        path, json={"item_id": tried[-1], "exclude_items": tried}, headers=auth_headers
    )
    assert response.status_code == 409
    assert response.json()["error_code"] == "NO_SWAP_LEFT"


async def test_swap_respects_rejections_and_other_users(
    suggest, wardrobe, client, auth_headers, db_session
):
    white, *rest = await wardrobe(*BASICS)
    outfit = (await suggest(path="suggest")).json()
    (pink,) = await wardrobe(("shirt", "pink"))
    db_session.add(
        RejectedCombination(
            outfit_id=uuid4(),
            user_id=white.user_id,
            item_ids=[pink.id, *(i.id for i in rest)],
            occasion="date",
        )
    )
    await db_session.commit()
    body = {"item_id": str(white.id)}
    blocked = await client.post(f"{URL}/{outfit['id']}/swap", json=body, headers=auth_headers)
    assert blocked.status_code == 409
    missing = await client.post(f"{URL}/{uuid4()}/swap", json=body, headers=auth_headers)
    assert missing.status_code == 404
    anonymous = await client.post(f"{URL}/{outfit['id']}/swap", json=body)
    assert anonymous.status_code == 401


async def test_an_answered_outfit_cannot_be_swapped(suggest, wardrobe, client, auth_headers):
    shirt, *_ = await wardrobe(*BASICS)
    outfit = (await suggest(path="suggest")).json()
    await client.post(f"{URL}/{outfit['id']}/accept", headers=auth_headers)
    response = await client.post(
        f"{URL}/{outfit['id']}/swap", json={"item_id": str(shirt.id)}, headers=auth_headers
    )
    assert response.status_code == 409


async def test_a_scheduled_outfit_counts_from_its_own_day(wardrobe, db_session, test_user):
    shirt, *_ = await wardrobe(*BASICS)
    today = get_user_today(test_user)
    shirt.last_worn_at = today
    await db_session.commit()
    service = RecommendationService(db_session)
    user = await db_session.get(type(test_user), test_user.id)
    await db_session.refresh(user, ["preferences"])
    outfit = await service.generate_recommendation(
        user=user,
        occasion="office",
        weather_override=weather(),
        source=OutfitSource.scheduled,
        single_outfit=True,
        scheduled_date=today + timedelta(days=1),
    )
    assert outfit.scheduled_for == today + timedelta(days=1)
    assert outfit.source == OutfitSource.scheduled


async def test_upstream_occasions_without_a_rule_still_work(suggest, wardrobe):
    await wardrobe(*BASICS)
    response = await suggest("brunch")
    assert response.status_code == 200, response.text


async def test_dirty_and_foreign_items_are_not_used(suggest, wardrobe, db_session):
    dirty, *_ = await wardrobe(("shirt", "pink"), needs_wash=True)
    await wardrobe(*BASICS)
    outfits = (await suggest()).json()
    assert all(str(dirty.id) not in _ids(o) for o in outfits)
    kept = (await suggest(include_items=[str(dirty.id)])).json()
    assert all(str(dirty.id) in _ids(o) for o in kept)
    unknown = await suggest(include_items=[str(uuid4())])
    assert unknown.json()["error_code"] == "ITEMS_NOT_FOUND"


async def test_the_office_limit_is_editable(client, auth_headers):
    path = "/api/v1/occasions/office"
    try:
        response = await client.patch(path, json={"top_repeat_days": 3}, headers=auth_headers)
        assert response.json()["top_repeat_days"] == 3
    finally:
        await client.patch(path, json={"top_repeat_days": 7}, headers=auth_headers)


async def test_the_saved_outfit_records_how_it_was_made(suggest, wardrobe, db_session):
    await wardrobe(*BASICS)
    (outfit,) = (await suggest()).json()
    saved = await db_session.get(Outfit, UUID(outfit["id"]))
    assert saved.ai_raw_response["_engine"] == "rules"
    assert set(saved.ai_raw_response["_parts"]) >= {"weather", "harmony", "freshness"}
