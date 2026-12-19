"""FORK: laundry, wash rules, region and occasions through the API (spec §4 and §7)."""

from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import delete, text

from app.models.item import ClothingItem, ItemStatus
from app.models.wardrobe import ClimateProfile, OccasionRule, WashRule
from app.utils.wardrobe_vocabulary import load_seed

API = "/api/v1"


@pytest_asyncio.fixture(autouse=True)
async def _seeded_rules(db_session):
    """The rule tables are shared by every test, so each one starts from the seed files."""

    async def reset():
        await db_session.rollback()
        for model in (WashRule, OccasionRule, ClimateProfile):
            await db_session.execute(delete(model))
        await db_session.execute(text("ALTER SEQUENCE wash_rules_id_seq RESTART WITH 1"))
        db_session.add_all(WashRule(**row) for row in load_seed("wash_rules"))
        db_session.add_all(
            OccasionRule(**row, position=i, is_active=True)
            for i, row in enumerate(load_seed("occasions"))
        )
        db_session.add_all(ClimateProfile(**row) for row in load_seed("climate_profiles"))
        await db_session.commit()

    await reset()
    yield
    await reset()


async def _add(db_session, user_id, type_="shirt", **fields):
    item = ClothingItem(
        id=uuid4(),
        user_id=user_id,
        type=type_,
        image_path=f"test/{uuid4()}.jpg",
        status=ItemStatus.ready,
        primary_color="blue",
        colors=["blue"],
        **fields,
    )
    db_session.add(item)
    await db_session.commit()
    return str(item.id)


@pytest.fixture
def api(client, auth_headers):
    async def call(method, path, expected=200, **json):
        response = await client.request(method, API + path, headers=auth_headers, json=json or None)
        assert response.status_code == expected, response.text
        return response.json()

    return call


async def test_three_wears_fill_the_basket_and_a_bulk_wash_empties_it(api, db_session, test_user):
    ids = [await _add(db_session, test_user.id) for _ in range(2)]
    blazer = await _add(db_session, test_user.id, "blazer")
    outfit = await api(
        "POST",
        "/outfits/studio",
        201,
        items=[*ids, blazer],
        occasion="office",
        scheduled_for="2026-10-01",
        mark_worn=True,
    )
    assert outfit["id"]
    seen = []
    for _ in range(2):
        seen.append((await api("GET", f"/items/{ids[0]}"))["wardrobe_status"])
        for item_id in ids:
            await api("POST", f"/items/{item_id}/wear", worn_at="2026-10-02")
    shirt = await api("GET", f"/items/{ids[0]}")
    assert [*seen, shirt["wardrobe_status"]] == ["worn", "worn", "laundry"]
    assert (shirt["wears_left"], shirt["needs_wash"]) == (0, True)

    basket = await api("GET", "/laundry")
    assert {item["id"] for item in basket["laundry"]} == set(ids)
    assert basket["dry_clean"] == []

    assert await api("POST", "/laundry/wash", item_ids=ids) == {"updated": 2}
    assert await api("GET", "/laundry") == {"laundry": [], "dry_clean": []}
    shirt = await api("GET", f"/items/{ids[0]}")
    assert (shirt["wardrobe_status"], shirt["wears_left"], shirt["needs_wash"]) == (
        "clean",
        3,
        False,
    )
    assert len(await api("GET", f"/items/{ids[0]}/wash-history")) == 1


async def test_send_by_hand_take_out_and_wash(api, db_session, test_user):
    coat = await _add(db_session, test_user.id, "coat")
    assert (await api("POST", "/laundry/send", item_ids=[coat])) == {"updated": 1}
    assert [i["id"] for i in (await api("GET", "/laundry"))["dry_clean"]] == [coat]
    await api("POST", "/laundry/send", item_ids=[coat], sent=False)
    assert (await api("GET", "/laundry"))["dry_clean"] == []
    await api("POST", "/laundry/send", item_ids=[coat])
    washed = await api("POST", f"/items/{coat}/wash", notes="by hand")
    assert (washed["wardrobe_status"], washed["sent_to_laundry"]) == ("clean", False)
    assert washed["wears_left"] is None


async def test_another_users_items_are_refused_and_nothing_is_washed(api, db_session, test_user):
    from app.models import User

    other = User(id=uuid4(), external_id=str(uuid4()), email=f"{uuid4()}@x.test", display_name="O")
    db_session.add(other)
    await db_session.commit()
    theirs = await _add(db_session, other.id, wears_since_wash=3)
    mine = await _add(db_session, test_user.id, wears_since_wash=3)
    for path in ("/laundry/wash", "/laundry/send"):
        await api("POST", path, 404, item_ids=[mine, theirs])
    assert (await api("GET", f"/items/{mine}"))["wears_since_wash"] == 3


async def test_undoing_a_wear_takes_the_item_out_of_the_basket(api, db_session, test_user):
    shirt = await _add(db_session, test_user.id, wears_since_wash=2)
    outfit = await api(
        "POST",
        "/outfits/studio",
        201,
        items=[shirt, await _add(db_session, test_user.id, "jeans")],
        occasion="office",
        scheduled_for="2026-10-01",
        mark_worn=True,
    )
    assert (await api("GET", f"/items/{shirt}"))["wardrobe_status"] == "laundry"
    from app.services.item_service import ItemService

    await ItemService(db_session).undo_outfit_wears(test_user.id, outfit["id"])
    await db_session.commit()
    after = await api("GET", f"/items/{shirt}")
    assert (after["wardrobe_status"], after["wears_since_wash"]) == ("worn", 2)


async def test_switching_region_recalculates_and_switches_back(api, db_session, test_user):
    shirt = await _add(db_session, test_user.id, wears_since_wash=2)
    assert (await api("GET", "/wardrobe-settings"))["region"] == "DE"
    assert (await api("PATCH", "/wardrobe-settings", region="IN"))["region"] == "IN"
    hot = await api("GET", f"/items/{shirt}")
    assert (hot["wash_limit"], hot["wardrobe_status"]) == (2, "laundry")
    await api("PATCH", "/wardrobe-settings", region="DE")
    back = await api("GET", f"/items/{shirt}")
    assert (back["wash_limit"], back["wardrobe_status"], back["needs_wash"]) == (3, "worn", False)


async def test_changing_a_rule_recalculates_items(api, db_session, test_user):
    shirt = await _add(db_session, test_user.id, wears_since_wash=2)
    rule = next(r for r in await api("GET", "/wash-rules") if r["type"] == "shirt")
    await api("PATCH", f"/wash-rules/{rule['id']}", wear_limit=2, care="dry_clean")
    assert (await api("GET", f"/items/{shirt}"))["wardrobe_status"] == "dry_clean"
    await api("PATCH", f"/wash-rules/{rule['id']}", 422, wear_limit=-1)
    await api("PATCH", "/wash-rules/99999", 404, wear_limit=1)


async def test_item_edits_move_limit_category_and_review(api, db_session, test_user):
    item = await _add(db_session, test_user.id, wears_since_wash=1, needs_review=True)
    edited = await api(
        "PATCH", f"/items/{item}", category="activewear", occasions=["gym"], needs_review=False
    )
    assert (edited["category"], edited["occasions"], edited["needs_review"]) == (
        "activewear",
        ["gym"],
        False,
    )
    assert (edited["wash_limit"], edited["wardrobe_status"]) == (1, "laundry")
    assert {"category", "occasions"} <= set(edited["tags"]["user_edited_keys"])
    never = await api("PATCH", f"/items/{item}", wash_interval=0)
    assert (never["wardrobe_status"], never["wears_left"]) == ("worn", None)
    for bad in ({"category": "hat"}, {"occasions": ["moon"]}, {"wash_interval": -1}):
        await api("PATCH", f"/items/{item}", 422, **bad)


async def test_category_and_swatches_follow_type_and_colours(api, db_session, test_user):
    item = await _add(db_session, test_user.id)
    edited = await api("PATCH", f"/items/{item}", type="kurta", colors=["yellow", "white"])
    assert (edited["category"], edited["wash_limit"]) == ("ethnic_top", 2)
    assert [c["family"] for c in edited["color_details"]] == ["yellow", "white"]


async def test_needs_review_filter(api, db_session, test_user):
    flagged = await _add(db_session, test_user.id, needs_review=True)
    await _add(db_session, test_user.id)
    listed = await api("GET", "/items?needs_review=true")
    assert [i["id"] for i in listed["items"]] == [flagged]


async def test_occasions_are_listed_and_editable(api):
    rows = await api("GET", "/occasions")
    assert [r["key"] for r in rows] == [r["key"] for r in load_seed("occasions")]
    haldi = await api(
        "PATCH",
        "/occasions/haldi",
        preferred_color_families=["yellow"],
        notes=None,
        is_active=False,
    )
    assert (haldi["preferred_color_families"], haldi["notes"], haldi["is_active"]) == (
        ["yellow"],
        None,
        False,
    )
    await api("PATCH", "/occasions/haldi", 422, formality_min=5)
    await api("PATCH", "/occasions/haldi", 422, preferred_color_families=["plaid"])
    await api("PATCH", "/occasions/nope", 404, notes="x")


async def test_everything_needs_a_login(client):
    for path in ("/occasions", "/wash-rules", "/wardrobe-settings", "/laundry"):
        assert (await client.get(API + path)).status_code == 401
