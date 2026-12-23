"""See it on me (spec §13 phase 6): the body photo goes to the local try-on service or nowhere."""

import io
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import httpx
import pytest
from PIL import Image

from app.api import tryon as api
from app.config import get_settings
from app.models.body import BodyProfile
from app.models.item import ClothingItem, ItemStatus
from app.services import tryon as service
from tests.test_outfit_engine import make

URL = "/api/v1/tryon"
MAC = "http://192.168.2.111:8765"
RESULT = b"\xff\xd8 a jpeg \xff\xd9"


def _jpeg() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (40, 80), "tan").save(out, "JPEG")
    return out.getvalue()


@pytest.fixture(autouse=True)
def folders(monkeypatch, tmp_path):
    settings = get_settings()
    monkeypatch.setattr(settings, "private_storage_path", str(tmp_path / "private"))
    monkeypatch.setattr(settings, "storage_path", str(tmp_path / "uploads"))
    monkeypatch.setattr(settings, "tryon_base_url", MAC)
    return tmp_path


@pytest.fixture(autouse=True)
def jobs(monkeypatch):
    started = []

    async def start(render):
        started.append(render.id)

    monkeypatch.setattr(api, "_start_job", start)
    return started


@pytest.fixture
def mac(monkeypatch):
    """Records every request the try-on code sends. `up` and `status` control the answers."""
    state = SimpleNamespace(seen=[], options=[], up=True, status=200)
    real = httpx.AsyncClient

    def handle(request: httpx.Request) -> httpx.Response:
        state.seen.append(request)
        if not state.up:
            raise httpx.ConnectError("asleep", request=request)
        if request.url.path == "/health":
            return httpx.Response(200, json={"ok": True})
        return httpx.Response(state.status, content=RESULT, headers={"content-type": "image/jpeg"})

    def client(**kwargs):
        state.options.append(kwargs)
        return real(transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr("app.services.tryon.httpx.AsyncClient", client)
    state.hosts = lambda: [r.url.host for r in state.seen]
    return state


async def _body_photo(db, user, folders) -> str:
    name = "body-test.jpg"
    folder = folders / "private" / str(user.id)
    folder.mkdir(parents=True)
    (folder / name).write_bytes(_jpeg())
    db.add(
        BodyProfile(
            user_id=user.id, best_colors=[], avoid_colors=[], status="idle", body_photo=name
        )
    )
    await db.commit()
    return name


async def _item(db, user, folders, kind, color="navy") -> ClothingItem:
    path = f"{user.id}/{uuid4().hex}.jpg"
    (folders / "uploads" / str(user.id)).mkdir(parents=True, exist_ok=True)
    (folders / "uploads" / path).write_bytes(_jpeg())
    item = ClothingItem(
        user_id=user.id, type=kind, primary_color=color, colors=[color],
        image_path=path, status=ItemStatus.ready,
    )  # fmt: skip
    db.add(item)
    await db.commit()
    return item


# --- what is rendered ---


def test_passes_go_top_then_bottom_then_layers_and_skip_the_rest():
    items = [make("jacket"), make("sneakers"), make("jeans"), make("watch"), make("t-shirt")]
    for item in items:
        item.image_path = f"u/{item.id}.jpg"
    the_plan = service.plan(items)
    assert [g.kind for g in the_plan.garments] == ["top", "bottom", "outer"]
    assert set(the_plan.not_shown) == {str(items[1].id), str(items[3].id)}


def test_the_purchase_replaces_the_wardrobe_piece_of_its_kind(tmp_path):
    shirt, jeans = make("shirt"), make("jeans")
    for item in (shirt, jeans):
        item.image_path = f"u/{item.id}.jpg"
    bought = service.Garment("check:1", "top", tmp_path / "check.jpg")
    the_plan = service.plan([shirt, jeans], bought)
    assert [g.ref for g in the_plan.garments] == ["check:1", str(jeans.id)]


def test_nothing_to_show_is_an_error():
    shoes = make("shoes")
    shoes.image_path = "u/s.jpg"
    with pytest.raises(ValueError):
        service.plan([shoes])


def test_cache_key_follows_photo_and_order(tmp_path):
    a = service.Garment("a", "top", tmp_path)
    b = service.Garment("b", "bottom", tmp_path)
    assert service.cache_key("p1", [a, b]) == service.cache_key("p1", [a, b])
    assert service.cache_key("p1", [a, b]) != service.cache_key("p2", [a, b])
    assert service.cache_key("p1", [a, b]) != service.cache_key("p1", [b, a])


# --- privacy: personal, local only ---


@pytest.mark.parametrize(
    "url", ["", "https://tryon.example.com", "http://8.8.8.8:8765", "https://api.openai.com/v1"]
)
def test_a_cloud_address_is_refused(monkeypatch, url):
    monkeypatch.setattr(get_settings(), "tryon_base_url", url)
    with pytest.raises(service.PrivacyError):
        service.service_url()


@pytest.mark.parametrize(
    "url",
    [
        MAC,
        "http://localhost:8765",
        "http://host.docker.internal:8765",
        "http://mac.tail1.ts.net:8765",
    ],
)
def test_a_local_address_is_allowed(monkeypatch, url):
    monkeypatch.setattr(get_settings(), "tryon_base_url", url)
    assert service.service_url() == url


@pytest.mark.asyncio
async def test_a_cloud_address_never_receives_the_photo(
    db_session, test_user, folders, mac, monkeypatch
):
    await _body_photo(db_session, test_user, folders)
    top = await _item(db_session, test_user, folders, "t-shirt")
    render, _ = await service.request(db_session, test_user.id, [top.id])
    await db_session.commit()
    monkeypatch.setattr(get_settings(), "tryon_base_url", "https://tryon.example.com")

    assert await service.run(db_session, render.id) == "failed"
    await db_session.refresh(render)
    assert render.error_code == "AI_LOCAL_ONLY"
    assert mac.seen == []


@pytest.mark.asyncio
async def test_personal_requests_follow_no_redirect_and_no_proxy(
    db_session, test_user, folders, mac
):
    await _body_photo(db_session, test_user, folders)
    top = await _item(db_session, test_user, folders, "t-shirt")
    render, _ = await service.request(db_session, test_user.id, [top.id])
    await db_session.commit()

    assert await service.run(db_session, render.id) == "done"
    assert mac.options
    assert all(o["follow_redirects"] is False and o["trust_env"] is False for o in mac.options)
    assert set(mac.hosts()) == {"192.168.2.111"}


# --- the job ---


@pytest.mark.asyncio
async def test_render_is_stored_next_to_the_uploads_and_cached(db_session, test_user, folders, mac):
    await _body_photo(db_session, test_user, folders)
    top = await _item(db_session, test_user, folders, "t-shirt")
    jeans = await _item(db_session, test_user, folders, "jeans", "blue")
    render, queued = await service.request(db_session, test_user.id, [jeans.id, top.id])
    await db_session.commit()
    assert queued

    assert await service.run(db_session, render.id) == "done"
    await db_session.refresh(render)
    assert render.image_path.startswith(f"{test_user.id}/tryon-")
    assert (folders / "uploads" / render.image_path).read_bytes() == RESULT
    post = next(r for r in mac.seen if r.url.path == "/tryon")
    assert b'name="kinds"\r\n\r\ntop,bottom' in post.content

    again, queued = await service.request(db_session, test_user.id, [top.id, jeans.id])
    assert again.id == render.id and not queued


@pytest.mark.asyncio
async def test_an_asleep_mac_waits_with_growing_gaps(db_session, test_user, folders, mac):
    mac.up = False
    await _body_photo(db_session, test_user, folders)
    top = await _item(db_session, test_user, folders, "t-shirt")
    render, _ = await service.request(db_session, test_user.id, [top.id])
    await db_session.commit()
    gaps = []
    for _ in range(3):
        assert await service.run(db_session, render.id) == "waiting"
        await db_session.refresh(render)
        gaps.append(round((render.next_try_at - datetime.now(UTC)).total_seconds() / 60))
        assert await service.run(db_session, render.id) is None  # not due yet
        render.next_try_at = datetime.now(UTC) - timedelta(seconds=1)
        await db_session.commit()
    assert gaps == [5, 10, 20]
    assert await service.due(db_session) == [render.id]

    mac.up = True
    assert await service.run(db_session, render.id) == "done"


@pytest.mark.asyncio
async def test_an_error_from_the_mac_fails_and_a_new_request_retries(
    db_session, test_user, folders, mac
):
    mac.status = 500
    await _body_photo(db_session, test_user, folders)
    top = await _item(db_session, test_user, folders, "t-shirt")
    render, _ = await service.request(db_session, test_user.id, [top.id])
    await db_session.commit()
    assert await service.run(db_session, render.id) == "failed"

    again, queued = await service.request(db_session, test_user.id, [top.id])
    assert again.id == render.id and queued and again.status == "queued"


# --- API ---


@pytest.mark.asyncio
async def test_no_body_photo_asks_for_one(client, auth_headers, db_session, test_user, folders):
    top = await _item(db_session, test_user, folders, "t-shirt")
    response = await client.post(URL, json={"item_ids": [str(top.id)]}, headers=auth_headers)
    assert response.status_code == 409
    assert response.json()["error_code"] == "NO_BODY_PHOTO"


@pytest.mark.asyncio
async def test_not_set_up_says_so(client, auth_headers, monkeypatch):
    monkeypatch.setattr(get_settings(), "tryon_base_url", "")
    response = await client.post(URL, json={"item_ids": []}, headers=auth_headers)
    assert response.status_code == 409
    assert response.json()["error_code"] == "TRYON_DISABLED"


@pytest.mark.asyncio
async def test_start_then_poll(client, auth_headers, db_session, test_user, folders, jobs):
    await _body_photo(db_session, test_user, folders)
    top = await _item(db_session, test_user, folders, "t-shirt")
    shoes = await _item(db_session, test_user, folders, "sneakers", "white")
    response = await client.post(
        URL, json={"item_ids": [str(top.id), str(shoes.id)]}, headers=auth_headers
    )
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "queued" and body["garments"] == 1
    assert body["estimate_seconds"] == get_settings().tryon_seconds_per_garment
    assert [n["id"] for n in body["not_shown"]] == [str(shoes.id)]
    assert body["note"] == "Shows colour and style, not real size or fit."
    assert len(jobs) == 1

    polled = await client.get(f"{URL}/{body['id']}", headers=auth_headers)
    assert polled.json()["status"] == "queued"
    assert polled.headers["cache-control"] == "private, no-store"


@pytest.mark.asyncio
async def test_an_unknown_render_is_not_found(client, auth_headers):
    response = await client.get(f"{URL}/{uuid4()}", headers=auth_headers)
    assert response.status_code == 404


# --- saved looks ---


@pytest.mark.asyncio
async def test_looks_are_numbered_in_order(db_session, test_user, folders):
    await _body_photo(db_session, test_user, folders)
    top = await _item(db_session, test_user, folders, "t-shirt")
    jeans = await _item(db_session, test_user, folders, "jeans", "blue")
    first, _ = await service.request(db_session, test_user.id, [top.id], occasion="casual")
    second, _ = await service.request(db_session, test_user.id, [top.id, jeans.id])
    again, _ = await service.request(db_session, test_user.id, [top.id], occasion="office")
    assert (first.number, second.number) == (1, 2)
    assert again.id == first.id and again.number == 1
    assert again.occasion == "casual"  # the first occasion stays


@pytest.mark.asyncio
async def test_lookup_finds_a_saved_look_and_never_starts_one(
    client, auth_headers, db_session, test_user, folders, mac, jobs
):
    await _body_photo(db_session, test_user, folders)
    top = await _item(db_session, test_user, folders, "t-shirt")
    shoes = await _item(db_session, test_user, folders, "sneakers", "white")

    nothing = await client.post(
        f"{URL}/lookup", json={"item_ids": [str(top.id)]}, headers=auth_headers
    )
    assert nothing.status_code == 200 and nothing.json() is None
    assert jobs == [] and mac.seen == []

    render, _ = await service.request(db_session, test_user.id, [top.id])
    await db_session.commit()
    assert await service.run(db_session, render.id) == "done"

    # Other shoes, same picture: shoes are not in it
    found = await client.post(
        f"{URL}/lookup", json={"item_ids": [str(top.id), str(shoes.id)]}, headers=auth_headers
    )
    body = found.json()
    assert body["id"] == str(render.id) and body["status"] == "done" and body["number"] == 1
    assert body["image_url"].startswith(f"/api/v1/images/{test_user.id}/tryon-")
    assert [i["id"] for i in body["items"]] == [str(top.id)]
    assert jobs == []


@pytest.mark.asyncio
async def test_lookup_without_a_body_photo_is_null(
    client, auth_headers, db_session, test_user, folders
):
    top = await _item(db_session, test_user, folders, "t-shirt")
    found = await client.post(
        f"{URL}/lookup", json={"item_ids": [str(top.id)]}, headers=auth_headers
    )
    assert found.status_code == 200 and found.json() is None


@pytest.mark.asyncio
async def test_my_looks_lists_finished_ones_newest_first(
    client, auth_headers, db_session, test_user, folders, mac
):
    await _body_photo(db_session, test_user, folders)
    top = await _item(db_session, test_user, folders, "t-shirt")
    jeans = await _item(db_session, test_user, folders, "jeans", "blue")
    shoes = await _item(db_session, test_user, folders, "sneakers", "white")
    one, _ = await service.request(db_session, test_user.id, [top.id])
    two, _ = await service.request(
        db_session, test_user.id, [top.id, jeans.id, shoes.id], occasion="casual"
    )
    pending, _ = await service.request(db_session, test_user.id, [jeans.id])
    await db_session.commit()
    for render in (one, two):
        assert await service.run(db_session, render.id) == "done"

    looks = (await client.get(f"{URL}/looks", headers=auth_headers)).json()
    assert [look["number"] for look in looks] == [2, 1]
    assert pending.number == 3
    newest = looks[0]
    assert [i["id"] for i in newest["items"]] == [str(top.id), str(jeans.id)]
    assert [i["id"] for i in newest["not_shown"]] == [str(shoes.id)]
    assert newest["occasion"] == "casual" and newest["from_check"] is False


@pytest.mark.asyncio
async def test_deleting_a_look_removes_its_picture(
    client, auth_headers, db_session, test_user, folders, mac
):
    await _body_photo(db_session, test_user, folders)
    top = await _item(db_session, test_user, folders, "t-shirt")
    render, _ = await service.request(db_session, test_user.id, [top.id])
    await db_session.commit()
    assert await service.run(db_session, render.id) == "done"
    await db_session.refresh(render)
    picture = folders / "uploads" / render.image_path

    response = await client.delete(f"{URL}/{render.id}", headers=auth_headers)
    assert response.status_code == 204
    assert not picture.exists()
    assert (await client.get(f"{URL}/looks", headers=auth_headers)).json() == []
    assert (await client.delete(f"{URL}/{render.id}", headers=auth_headers)).status_code == 404
