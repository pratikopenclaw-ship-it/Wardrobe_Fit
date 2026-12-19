"""The in-store check: who reads the photo, the verdict, and buying (spec §11)."""

import io
import json
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4

import httpx
import pytest
from PIL import Image
from sqlalchemy import func, select, text

from app.config import get_settings
from app.models.body import BodyProfile
from app.models.item import ClothingItem, ItemStatus
from app.models.preference import UserPreference
from app.models.store_check import StoreCheck
from app.models.user import User
from app.models.wardrobe import ScoringWeight, WardrobeSettings
from app.services.ai_privacy import api_key_for
from app.services.outfit_engine.context import DEFAULT_WEIGHTS
from app.services.private_photos import photo_path
from app.services.store_check import service
from app.services.store_check.verdict import find_duplicates
from tests.migration_helpers import migration_downgrade

URL = "/api/v1/store-checks"
LOCAL = "http://192.168.2.111:11434/v1"
MAC, CLOUD = "192.168.2.111", "ollama.com"
CHINOS = {
    "type": "pants", "subtype": "chinos", "primary_color": "beige", "pattern": "solid",
    "colors": [{"name": "sand", "family": "beige", "hex": "#d9c7a3", "share": 100}],
    "material": "cotton", "formality": "smart-casual", "fit": "slim",
    "style": ["classic"], "season": ["all-season"], "occasions": ["office"],
}  # fmt: skip


def photo(size=(1200, 900)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (200, 180, 140)).save(out, format="JPEG")
    return out.getvalue()


class Network:
    """Stands in for the Mac and the cloud, and records every request."""

    def __init__(self):
        self.up = {MAC, CLOUD}
        self.answers = {MAC: CHINOS, CLOUD: CHINOS}
        self.status = {}
        self.seen: list[httpx.Request] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        self.seen.append(request)
        if host not in self.up:
            raise httpx.ConnectTimeout("asleep", request=request)
        if request.method == "GET":
            return httpx.Response(200, json={"data": []})
        if host in self.status:
            return httpx.Response(self.status[host], json={"error": "no"})
        answer = self.answers[host]
        content = answer if isinstance(answer, str) else json.dumps(answer)
        choice = {"message": {"content": content}, "finish_reason": "stop"}
        return httpx.Response(200, json={"choices": [choice]})

    def asked(self) -> list[str]:
        return [request.url.host for request in self.seen if request.method == "POST"]


@pytest.fixture
def network(monkeypatch, session_maker, tmp_path) -> Network:
    net = Network()
    real = httpx.AsyncClient

    def client(**kwargs):
        return real(transport=httpx.MockTransport(net.handle), **kwargs)

    # Only the AI client: the test's own client has to keep working.
    for module in ("ai_service", "ai_privacy"):
        monkeypatch.setattr(f"app.services.{module}.httpx", _HttpxWith(client))
    monkeypatch.setattr("app.services.ai_service.AI_RETRY_MAX_BACKOFF_S", 0)
    monkeypatch.setattr(service, "async_session_maker", session_maker)
    settings = get_settings()
    for name, value in {
        "ai_base_url": LOCAL, "ai_vision_model": "qwen3-vl:8b-instruct", "ai_api_key": "mac-key",
        "ollama_api_key": "cloud-key", "private_storage_path": str(tmp_path),
    }.items():  # fmt: skip
        monkeypatch.setattr(settings, name, value)
    return net


class _HttpxWith:
    def __init__(self, client):
        self.AsyncClient = client

    def __getattr__(self, name):
        return getattr(httpx, name)


@pytest.fixture
def call(client, auth_headers):
    async def send(method, path="", expected=200, **kwargs):
        response = await client.request(method, f"{URL}{path}", headers=auth_headers, **kwargs)
        assert response.status_code == expected, response.text
        if expected < 400:
            assert response.headers["cache-control"] == "private, no-store"
        return response.json() if response.content else None

    return send


@pytest.fixture
def check(call, network):
    """Uploads a photo and returns the check after the photo was read."""

    async def run(shows_me=False, **data):
        created = await call(
            "POST",
            expected=201,
            files={"image": ("shop.jpg", photo(), "image/jpeg")},
            data={"shows_me": str(shows_me).lower(), **data},
        )
        assert (created["status"], created["result"]) == ("reading", None)
        return await call("GET", f"/{created['id']}")

    return run


@pytest.fixture
def own(db_session, test_user):
    async def add(kind, color, formality="smart-casual", **extra) -> ClothingItem:
        item = ClothingItem(
            user_id=test_user.id, type=kind, primary_color=color, colors=[color],
            formality=formality, image_path=f"test/{uuid4()}.jpg", status=ItemStatus.ready, **extra,
        )  # fmt: skip
        db_session.add(item)
        await db_session.commit()
        return item

    return add


def codes(result) -> list[str]:
    return [reason["code"] for reason in result["reasons"]]


# --- who reads the photo ---


async def test_the_mac_answers_first(check, network):
    found = await check()
    assert (found["status"], found["engine"]) == ("done", "local")
    assert (found["tags"]["type"], found["tags"]["fit"]) == ("pants", "slim")
    # One call: the description is not needed in a shop.
    assert network.asked() == [MAC]


@pytest.mark.parametrize("how", ["asleep", "broken"])
async def test_the_cloud_takes_over_for_a_photo_of_the_item(check, network, how):
    if how == "asleep":
        network.up.discard(MAC)
    else:
        network.status[MAC] = 500
    found = await check()
    assert (found["status"], found["engine"]) == ("done", "cloud")
    assert network.asked()[-1] == CLOUD
    if how == "asleep":
        assert network.asked() == [CLOUD]


@pytest.mark.parametrize("how", ["asleep", "broken", "unreadable"])
async def test_a_photo_of_the_user_never_reaches_the_cloud(
    check, call, network, db_session, test_user, how
):
    # Not even one that was added under Settings.
    cloud = {"url": "https://ollama.com/v1", "name": "mine", "vision_model": "m", "enabled": True}
    db_session.add(UserPreference(user_id=test_user.id, ai_endpoints=[cloud]))
    await db_session.commit()
    if how == "asleep":
        network.up.discard(MAC)
    elif how == "broken":
        network.status[MAC] = 500
    else:
        network.answers[MAC] = "I see a person"
    found = await check(shows_me=True)
    await call("POST", f"/{found['id']}/read")
    assert found["status"] == "needs_tags"
    assert found["error"]["code"]
    assert {request.url.host for request in network.seen} == {MAC}


async def test_a_photo_of_the_user_is_read_by_the_mac(check, network):
    found = await check(shows_me=True)
    assert (found["status"], found["engine"]) == ("done", "local")
    assert {request.url.host for request in network.seen} == {MAC}


async def test_the_client_has_to_say_whether_the_user_is_in_the_photo(call, network):
    files = {"image": ("shop.jpg", photo(), "image/jpeg")}
    await call("POST", expected=422, files=files)
    assert network.seen == []


async def test_without_a_cloud_key_the_cloud_is_never_asked(check, network, monkeypatch):
    monkeypatch.setattr(get_settings(), "ollama_api_key", None)
    network.up.discard(MAC)
    found = await check()
    assert (found["status"], found["error"]["code"]) == ("needs_tags", "AI_UNREACHABLE")
    assert network.asked() == []


async def test_each_key_goes_to_its_own_address(check, network):
    network.status[MAC] = 500
    await check()
    sent = {r.url.host: r.headers.get("authorization") for r in network.seen if r.method == "POST"}
    assert sent == {MAC: "Bearer mac-key", CLOUD: "Bearer cloud-key"}


@pytest.mark.parametrize(
    ("url", "key"),
    [
        (LOCAL, "mac-key"),
        ("http://localhost:11434/v1", "mac-key"),
        ("https://ollama.com/v1", "cloud-key"),
        ("http://ollama.com/v1", None),
        ("https://ollama.com.evil.com/v1", None),
        ("https://api.openai.com/v1", None),
        ("http://[bad", None),
        ("", None),
    ],
)
def test_no_key_for_strangers(network, url, key):
    assert api_key_for(url) == key


async def test_a_retired_cloud_model_is_reported(check, network):
    network.up.discard(MAC)
    network.status[CLOUD] = 410
    found = await check()
    assert found["error"] == {"code": "AI_HTTP_ERROR", "params": {"status": 410}}


# --- no AI: the user says what it is ---


async def test_the_user_names_the_item_when_no_ai_answers(check, call, network, own):
    network.up.clear()
    await own("shirt", "white")
    found = await check()
    assert found["status"] == "needs_tags"
    tags = {"type": "pants", "primary_color": "beige"}
    done = await call("PATCH", f"/{found['id']}", json={"tags": tags})
    assert (done["status"], done["engine"], done["error"]) == ("done", "rules", None)
    assert done["result"]["outfits"] == 1


async def test_what_the_ai_could_read_is_kept_for_the_form(check, network, monkeypatch):
    network.up.discard(CLOUD)
    network.answers[MAC] = {"type": "spacesuit", "primary_color": "beige", "pattern": "striped"}
    found = await check()
    assert found["status"] == "needs_tags"
    assert (found["tags"]["primary_color"], found["tags"]["pattern"]) == ("beige", "striped")


async def test_a_correction_changes_the_verdict(check, call, own):
    await own("pants", "beige", subtype="chinos")
    found = await check()
    assert found["result"]["duplicates"]
    tags = {"type": "pants", "primary_color": "green", "fit": "relaxed"}
    fixed = await call("PATCH", f"/{found['id']}", json={"tags": tags})
    assert fixed["result"]["duplicates"] == []
    assert fixed["tags"]["fit"] == "relaxed"


async def test_unknown_words_and_empty_changes_are_refused(check, call):
    found = await check()
    bad = {"type": "spacesuit", "primary_color": "beige"}
    await call("PATCH", f"/{found['id']}", expected=422, json={"tags": bad})
    await call("PATCH", f"/{found['id']}", expected=422, json={})


# --- the verdict ---


async def test_an_essential_that_unlocks_outfits_is_a_buy(check, own):
    for color in ("white", "light-blue", "navy"):
        await own("shirt", color)
    result = (await check(price="60"))["result"]
    assert result["verdict"] == "buy"
    assert result["outfits"] == 3
    assert result["by_occasion"]["office"] == 3
    assert "essential:beige-chinos" in {gap["key"] for gap in result["gaps"]}
    assert 2 <= len(result["reasons"]) <= 4
    assert (result["wears_per_year"], result["cost_per_wear"]) == (50, 1.2)


async def test_something_the_user_owns_already_is_a_skip(check, own):
    await own("shirt", "white")
    twin = await own("pants", "beige", subtype="chinos", pattern="solid")
    await own("pants", "black", subtype="chinos")
    await own("pants", "beige", subtype="cargo")
    result = (await check())["result"]
    assert result["verdict"] == "skip"
    assert [item["id"] for item in result["duplicates"]] == [str(twin.id)]
    assert result["reasons"][0] == {"code": "duplicate", "good": False, "count": 1, "text": None}


def test_a_duplicate_looks_alike():
    def make(**fields):
        base = {"id": uuid4(), "type": "shirt", "primary_color": "navy", "color_details": []}
        return ClothingItem(**(base | fields))

    def seen(value):
        return [{"family": "navy", "name": "navy", "hex": value, "share": 100}]

    new = make(color_details=seen("#1b2a4a"))
    near = make(color_details=seen("#1f2f52"))
    far = make(color_details=seen("#3c5fa8"))
    striped, polo = make(pattern="striped"), make(type="polo")
    unknown = make(primary_color=None)
    assert find_duplicates(new, [far, near, striped, polo, unknown], 10) == [near]
    assert find_duplicates(unknown, [near], 10) == []


async def test_palette_and_fit_come_from_the_confirmed_profile(check, db_session, test_user):
    profile = BodyProfile(
        user_id=test_user.id,
        shape="rectangle",
        best_colors=[{"name": "Olive", "hex": "#707b52"}],
        avoid_colors=[{"name": "Sand", "hex": "#d8c3a5"}],
    )
    db_session.add(profile)
    await db_session.commit()
    assert (await check())["result"]["palette"] is None

    profile.confirmed_at = datetime.now(UTC)
    await db_session.commit()
    result = (await check())["result"]
    assert result["palette"] == "avoid"
    # Trousers are far from the face, so this alone speaks for nothing.
    assert next(r for r in result["reasons"] if r["code"] == "color_avoid_far")["good"] is None


async def test_the_fit_rules_speak_for_a_top(check, network, db_session, test_user):
    shirt = CHINOS | {"type": "shirt", "subtype": None, "fit": "oversized"}
    network.answers[MAC] = shirt
    db_session.add(
        BodyProfile(user_id=test_user.id, shape="rectangle", confirmed_at=datetime.now(UTC),
                    best_colors=[], avoid_colors=[])
    )  # fmt: skip
    await db_session.commit()
    result = (await check())["result"]
    assert result["fit"] == [{"advice": "Oversized tops hide the waist.", "good": False}]
    assert "fit_bad" in codes(result)


@pytest.mark.parametrize("kind", ["sneakers", "belt", "kurta", "shirt"])
async def test_every_kind_gets_two_to_four_reasons(check, network, kind):
    network.answers[MAC] = CHINOS | {"type": kind, "subtype": None}
    result = (await check())["result"]
    assert 2 <= len(result["reasons"]) <= 4
    assert result["verdict"] in ("buy", "maybe", "skip")
    assert result["outfits"] == (None if kind == "belt" else 0)


async def test_a_price_can_be_added_later(check, call, db_session, test_user):
    db_session.add(WardrobeSettings(user_id=test_user.id, region="IN"))
    await db_session.commit()
    found = await check()
    assert (found["currency"], found["result"]["cost_per_wear"]) == ("INR", None)
    priced = await call("PATCH", f"/{found['id']}", json={"price": 2500, "size": "32"})
    assert (priced["result"]["cost_per_wear"], priced["size"]) == (50, "32")
    assert priced["engine"] == "local"
    await call("PATCH", f"/{found['id']}", expected=422, json={"price": -1})


# --- buying ---


async def test_buying_needs_no_second_photo(check, call, db_session, test_user):
    found = await check(price="59.90", size="32")
    bought = await call("POST", f"/{found['id']}/buy")
    item = await db_session.get(ClothingItem, UUID(bought["item_id"]))
    assert (item.type, item.subtype, item.category) == ("pants", "chinos", "bottom")
    assert (item.status, item.wardrobe_status) == (ItemStatus.ready, "clean")
    assert item.purchase_price == Decimal("59.90")
    assert isinstance(item.purchase_date, date)
    assert item.tags["size"] == "32"
    assert item.color_details[0]["hex"] == "#d9c7a3"
    assert item.occasions == ["office"]
    assert item.wash_limit == 4
    assert (Path(get_settings().storage_path) / item.image_path).is_file()

    again = await call("POST", f"/{found['id']}/buy")
    assert again["item_id"] == bought["item_id"]
    assert await db_session.scalar(select(func.count()).select_from(ClothingItem).where(
        ClothingItem.user_id == test_user.id)) == 1  # fmt: skip
    await call("PATCH", f"/{found['id']}", expected=409, json={"size": "34"})
    await call("POST", f"/{found['id']}/read", expected=409)


async def test_a_photo_of_the_user_never_becomes_a_wardrobe_photo(check, call, db_session):
    found = await check(shows_me=True)
    await call("POST", f"/{found['id']}/buy", expected=400)
    files = {"image": ("item.jpg", photo((500, 700)), "image/jpeg")}
    bought = await call("POST", f"/{found['id']}/buy", files=files)
    item = await db_session.get(ClothingItem, UUID(bought["item_id"]))
    with Image.open(Path(get_settings().storage_path) / item.image_path) as stored:
        assert stored.size == (500, 700)


async def test_nothing_to_buy_before_the_verdict(check, call, network):
    network.up.clear()
    found = await check()
    await call("POST", f"/{found['id']}/buy", expected=409)


# --- the rest ---


async def test_the_photo_is_private_and_goes_with_the_check(
    check, call, client, auth_headers, db_session, test_user
):
    found = await check()
    row = await db_session.get(StoreCheck, UUID(found["id"]))
    path = photo_path(test_user.id, row.photo)
    assert path.is_file()
    url = f"{URL}/{found['id']}/photo"
    assert (await client.get(url)).status_code == 401
    served = await client.get(url, headers=auth_headers)
    assert (served.status_code, served.headers["cache-control"]) == (200, "private, no-store")
    await call("DELETE", f"/{found['id']}", expected=204)
    assert not path.exists()
    await call("GET", f"/{found['id']}", expected=404)


async def test_deleting_a_check_keeps_the_bought_item(check, call, db_session):
    found = await check()
    bought = await call("POST", f"/{found['id']}/buy")
    await call("DELETE", f"/{found['id']}", expected=204)
    assert await db_session.get(ClothingItem, UUID(bought["item_id"]))


async def test_checks_of_others_are_not_found(call, network, db_session):
    other = User(external_id=f"o-{uuid4()}", email=f"{uuid4()}@example.com", display_name="Other")
    db_session.add(other)
    await db_session.flush()
    theirs = StoreCheck(user_id=other.id, shows_me=False, photo="x.jpg", currency="EUR",
                        status="done", tags={})  # fmt: skip
    db_session.add(theirs)
    await db_session.commit()
    for method, path in (("GET", ""), ("GET", "/photo"), ("POST", "/buy"), ("DELETE", "")):
        await call(method, f"/{theirs.id}{path}", expected=404)
    assert await call("GET") == []


async def test_a_lost_reader_does_not_block_the_check(call, network, db_session, test_user):
    row = StoreCheck(user_id=test_user.id, shows_me=False, photo="x.jpg", currency="EUR",
                     status="reading", tags={},
                     started_at=datetime.now(UTC) - timedelta(minutes=10))  # fmt: skip
    db_session.add(row)
    await db_session.commit()
    (found,) = await call("GET")
    assert (found["status"], found["error"]["code"]) == ("needs_tags", "ANALYSIS_TIMED_OUT")


async def test_a_late_answer_does_not_replace_the_users(check, call, network, db_session):
    network.up.clear()
    found = await check()
    tags = {"type": "shirt", "primary_color": "white"}
    await call("PATCH", f"/{found['id']}", json={"tags": tags})
    network.up.add(MAC)
    await service.run_reader(UUID(found["id"]), datetime.now(UTC))
    assert (await call("GET", f"/{found['id']}"))["tags"]["type"] == "shirt"


async def test_the_photo_can_be_read_again(check, call, network):
    network.up.clear()
    found = await check()
    network.up.add(MAC)
    assert (await call("POST", f"/{found['id']}/read"))["status"] == "reading"
    assert (await call("GET", f"/{found['id']}"))["engine"] == "local"


async def test_seeds_and_migration(db_session):
    stored = {row.key: row.value for row in await db_session.scalars(select(ScoringWeight))}
    assert stored == DEFAULT_WEIGHTS
    async with migration_downgrade(db_session, "f4c5d6e7f8a9"):
        tables = await db_session.scalar(text("SELECT to_regclass('store_checks')"))
        left = await db_session.scalar(
            text("SELECT count(*) FROM scoring_weights WHERE key LIKE 'wears_%'")
        )
        assert (tables, left) == (None, 0)
        await db_session.commit()
    assert await db_session.scalar(text("SELECT to_regclass('store_checks')"))
