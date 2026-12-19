"""Gap report, reuse list, essentials and stores through the API (spec §8 to §10)."""

from datetime import UTC, datetime, timedelta
from urllib.parse import unquote
from uuid import uuid4

import pytest
from sqlalchemy import select, text

from app.models.body import BodyProfile
from app.models.item import ClothingItem, ItemStatus
from app.models.shopping import Essential, PaletteCategory, ReuseSnooze, Store
from app.models.user import User
from app.models.wardrobe import ScoringWeight
from app.services.ai_service import AIService
from app.utils.timezone import get_user_today
from tests.migration_helpers import migration_downgrade

API = "/api/v1"


@pytest.fixture(autouse=True)
def no_ai(monkeypatch):
    """This phase is rules only: any AI call fails the test."""

    def fail(*args, **kwargs):
        raise AssertionError("no AI call is allowed here")

    monkeypatch.setattr(AIService, "__init__", fail)


@pytest.fixture
def add(db_session, test_user):
    async def call(kind, color, formality="smart-casual", user_id=None, **extra) -> ClothingItem:
        item = ClothingItem(
            user_id=user_id or test_user.id,
            type=kind,
            primary_color=color,
            colors=[color],
            formality=formality,
            image_path=f"test/{uuid4()}.jpg",
            **({"status": ItemStatus.ready} | extra),
        )
        db_session.add(item)
        await db_session.commit()
        return item

    return call


@pytest.fixture
def call(client, auth_headers):
    async def send(method, path, expected=200, **kwargs):
        response = await client.request(method, f"{API}{path}", headers=auth_headers, **kwargs)
        assert response.status_code == expected, response.text
        return response.json() if response.content else None

    return send


async def test_the_report_counts_names_and_links(call, add):
    await add("shirt", "white")
    await add("pants", "gray")
    report = await call("GET", "/wardrobe-gaps")
    assert (report["region"], report["item_count"], report["has_palette"]) == ("DE", 2, False)
    office = next(o for o in report["occasions"] if o["key"] == "office")
    assert office == {
        "key": "office", "name": "Office", "outfits": 1, "is_low": True, "has_shoes": False,
    }  # fmt: skip
    gaps = {gap["key"]: gap for gap in report["gaps"]}
    assert "essential:white-shirt" not in gaps
    chinos = gaps["essential:beige-chinos"]
    assert chinos["outfits"] == 1
    assert chinos["by_occasion"]["office"] == 1
    urls = {link["key"]: link["url"] for link in chinos["links"]}
    assert unquote(urls["zalando"]).endswith("?q=Herren Chino beige")
    assert unquote(urls["myntra"]).endswith("rawQuery=beige chinos men")
    assert gaps["essential:white-sneakers"]["outfits"] == 1
    assert gaps["essential:brown-belt"]["outfits"] is None


async def test_items_that_are_not_in_the_wardrobe_do_not_count(call, add, db_session):
    other = User(external_id=f"o-{uuid4()}", email=f"{uuid4()}@example.com", display_name="Other")
    db_session.add(other)
    await db_session.commit()
    await add("shirt", "white", is_archived=True)
    await add("shirt", "white", wardrobe_status="retired")
    await add("shirt", "white", status=ItemStatus.processing)
    await add("shirt", "white", user_id=other.id)
    report = await call("GET", "/wardrobe-gaps")
    assert report["item_count"] == 0
    assert "essential:white-shirt" in {gap["key"] for gap in report["gaps"]}


async def test_dirty_clothes_still_count(call, add):
    await add("shirt", "white", wardrobe_status="laundry", needs_wash=True)
    assert (await call("GET", "/wardrobe-gaps"))["item_count"] == 1


async def test_only_a_confirmed_profile_gives_palette_gaps(call, db_session, test_user):
    profile = BodyProfile(
        user_id=test_user.id,
        best_colors=[{"name": "Olive", "hex": "#6b6b2f"}],
        avoid_colors=[{"name": "Pure white", "hex": "#ffffff"}],
    )
    db_session.add(profile)
    await db_session.commit()
    before = await call("GET", "/wardrobe-gaps")
    assert not before["has_palette"]
    assert {gap["source"] for gap in before["gaps"]} == {"essential"}

    profile.confirmed_at = datetime.now(UTC)
    await db_session.commit()
    report = await call("GET", "/wardrobe-gaps")
    assert report["has_palette"]
    palette = [gap for gap in report["gaps"] if gap["source"] == "palette"]
    assert {gap["color_name"] for gap in palette} == {"Olive"}
    assert {gap["key"] for gap in report["gaps"] if gap["avoid_color"]} == {
        "essential:white-shirt",
        "essential:white-t-shirt",
    }


async def test_links_hold_no_measurements(call, db_session, test_user):
    test_user.body_measurements = {"waist": 987, "chest": 876, "shirt_size": "QQQ"}
    await db_session.commit()
    report = await call("GET", "/wardrobe-gaps")
    text = str(report)
    assert not any(value in text for value in ("987", "876", "QQQ"))


async def test_reading_the_lists_changes_nothing(call, add, db_session):
    item = await add("t-shirt", "red", "casual")
    for _ in range(2):
        await call("GET", "/wardrobe-gaps")
        reuse = await call("GET", "/reuse")
        assert [c["item"]["id"] for c in reuse["candidates"]] == [str(item.id)]
    assert not db_session.new
    assert not db_session.dirty
    await db_session.refresh(item)
    assert (item.wardrobe_status, item.is_archived) == ("clean", False)


async def test_a_candidate_says_why(call, add, test_user):
    worn = get_user_today(test_user) - timedelta(days=200)
    await add("shirt", "pink", last_worn_at=worn)
    (candidate,) = (await call("GET", "/reuse"))["candidates"]
    assert (candidate["outfits"], candidate["idle_days"]) == (0, 200)
    assert candidate["rescue"][0]["outfits"] > 0


async def test_keeping_an_item_hides_it_for_ninety_days(call, add, db_session, test_user):
    item = await add("t-shirt", "red", "casual")
    await call("POST", f"/reuse/{item.id}/keep")
    await call("POST", f"/reuse/{item.id}/keep")
    reuse = await call("GET", "/reuse")
    assert (reuse["candidates"], reuse["snooze_days"]) == ([], 90)

    today = get_user_today(test_user)
    snooze = await db_session.get(ReuseSnooze, item.id, populate_existing=True)
    assert snooze.until == today + timedelta(days=90)
    snooze.until = today
    await db_session.commit()
    assert len((await call("GET", "/reuse"))["candidates"]) == 1


async def test_send_and_restore(call, add, db_session):
    item = await add("t-shirt", "red", "casual", wears_since_wash=3, wear_count=3)
    await call("POST", f"/reuse/{item.id}/send")
    await call("POST", f"/reuse/{item.id}/send")
    await db_session.refresh(item)
    assert (item.wardrobe_status, item.is_archived, item.wear_count) == ("reused", True, 3)
    reuse = await call("GET", "/reuse")
    assert reuse["candidates"] == []
    assert [sent["id"] for sent in reuse["sent"]] == [str(item.id)]
    assert (await call("GET", "/items"))["total"] == 0

    await call("POST", f"/reuse/{item.id}/restore")
    await db_session.refresh(item)
    # The wash rules decide again: three wears is the limit for a T-shirt.
    assert (item.wardrobe_status, item.is_archived) == ("laundry", False)
    assert (await call("GET", "/reuse"))["sent"] == []


async def test_upstreams_restore_also_ends_the_reuse(call, add, db_session):
    item = await add("t-shirt", "red", "casual")
    await call("POST", f"/reuse/{item.id}/send")
    await call("POST", f"/items/{item.id}/restore")
    await db_session.refresh(item)
    assert item.wardrobe_status == "clean"


async def test_restore_leaves_other_archived_items_alone(call, add, db_session):
    item = await add("shirt", "white", is_archived=True, status=ItemStatus.archived)
    await call("POST", f"/reuse/{item.id}/restore")
    await call("POST", f"/reuse/{item.id}/send", 409)
    await db_session.refresh(item)
    assert item.is_archived


@pytest.mark.parametrize("action", ["keep", "send", "restore"])
async def test_somebody_elses_item_is_not_found(call, add, db_session, action):
    other = User(external_id=f"o-{uuid4()}", email=f"{uuid4()}@example.com", display_name="Other")
    db_session.add(other)
    await db_session.commit()
    item = await add("shirt", "white", user_id=other.id)
    await call("POST", f"/reuse/{item.id}/{action}", 404)


# The rule tables are shared by all tests of one run, so every test below cleans up after itself.
async def test_essentials_can_be_added_edited_and_deleted(call):
    count = len(await call("GET", "/essentials"))
    assert count == 17
    body = {"name": " Green polo ", "types": ["polo"], "colors": ["green"], "subtype": "pique"}
    added = await call("POST", "/essentials", 201, json=body)
    assert (added["name"], added["formality"], added["position"]) == (
        "Green polo",
        "smart-casual",
        17,
    )
    path = f"/essentials/{added['key']}"
    assert f"essential:{added['key']}" in {
        gap["key"] for gap in (await call("GET", "/wardrobe-gaps"))["gaps"]
    }
    edited = await call("PATCH", path, json={"is_active": False, "subtype": None, "name": None})
    assert (edited["is_active"], edited["subtype"], edited["name"]) == (False, None, "Green polo")
    assert f"essential:{added['key']}" not in {
        gap["key"] for gap in (await call("GET", "/wardrobe-gaps"))["gaps"]
    }
    await call("DELETE", path, 204)
    await call("DELETE", path, 404)
    assert len(await call("GET", "/essentials")) == count


async def test_stores_can_be_added_edited_and_deleted(call):
    assert len(await call("GET", "/stores")) == 21
    body = {
        "name": "Breuninger", "country": "DE", "categories": ["western"],
        "search_url": "https://example.de/suche?q={query}",
    }  # fmt: skip
    added = await call("POST", "/stores", 201, json=body)
    path = f"/stores/{added['key']}"

    async def linked() -> bool:
        gaps = (await call("GET", "/wardrobe-gaps"))["gaps"]
        shirt = next(gap for gap in gaps if gap["key"] == "essential:white-shirt")
        return added["key"] in {link["key"] for link in shirt["links"]}

    assert await linked()
    await call("PATCH", path, json={"is_active": False})
    assert not await linked()
    await call("DELETE", path, 204)


@pytest.mark.parametrize(
    "url",
    [
        "http://example.de/?q={query}",
        "javascript:alert('{query}')",
        "https://example.de/?q=shirt",
        "https://{query}.example.de/",
        "https://example.de/{query}?q={query}",
        "https:///?q={query}",
    ],
)
async def test_bad_store_addresses_are_refused(call, url):
    body = {"name": "X", "country": "DE", "categories": ["western"], "search_url": url}
    await call("POST", "/stores", 422, json=body)


@pytest.mark.parametrize(
    "change", [{"types": []}, {"types": ["toga"]}, {"colors": ["mauve"]}, {"formality": "royal"}]
)
async def test_bad_essentials_are_refused(call, change):
    await call("POST", "/essentials", 422, json={"name": "X", "types": ["shirt"]} | change)


async def test_migration_goes_down_and_up(db_session):
    async with migration_downgrade(db_session, "f2b3c4d5e6f8"):
        assert await db_session.scalar(text("SELECT to_regclass('stores')")) is None
        assert await db_session.get(ScoringWeight, "harmony")
        assert await db_session.get(ScoringWeight, "coverage_min") is None
    db_session.expire_all()
    for model, count in ((Essential, 17), (PaletteCategory, 4), (Store, 21)):
        assert len((await db_session.scalars(select(model))).all()) == count
    assert (await db_session.get(ScoringWeight, "reuse_snooze_days")).value == 90
