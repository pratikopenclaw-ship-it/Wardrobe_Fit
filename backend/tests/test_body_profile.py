"""Body profile: rules, privacy of the photos, the analysis job and scoring (spec §6)."""

import io
import json
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from PIL import Image
from sqlalchemy import select, text

from app.api import body_profile as api
from app.api.auth import create_access_token
from app.config import get_settings
from app.models.body import BodyProfile
from app.models.preference import UserPreference
from app.models.user import User
from app.services import body_profile as service
from app.services.ai_service import AIService
from app.services.outfit_engine.context import load_context
from app.services.outfit_engine.personal import PersonalRules
from app.services.outfit_engine.score import Scorer
from tests.engine_helpers import seed
from tests.identity_helpers import add_users_with_identities
from tests.migration_helpers import migration_downgrade
from tests.test_outfit_engine import context, make, weather

URL = "/api/v1/body-profile"
LOCAL = "http://192.168.2.111:11434/v1"
MEASURED = {"chest": 100, "waist": 85, "hips": 98, "shoulder": 45}
FACE = {"skin_depth": "Medium", "undertone": "warm", "contrast": "medium"}
VALUES = {
    "shape": "rectangle",
    "undertone": "warm",
    "contrast": "medium",
    "skin_depth": "medium",
    "best_colors": [{"name": "Olive", "hex": "#6B6B2F"}],
    "avoid_colors": [{"name": "Icy blue", "hex": "#dbe9f4"}],
}


# --- rules ---


@pytest.mark.parametrize(
    ("chest", "waist", "hips", "shoulder", "expected"),
    [
        (100, 100, 100, 45, "oval"),
        (100, 90, 104, 45, "triangle"),
        (110, 85, 98, 49, "inverted_triangle"),
        (110, 85, 98, None, "trapezoid"),
        (100, 85, 98, 45, "trapezoid"),
        (100, 92, 98, 45, "rectangle"),
        (100, None, 98, 45, None),
        (100, 85, None, 45, None),
    ],
)
def test_shape_from_the_seeded_limits(chest, waist, hips, shoulder, expected):
    measured = {"chest": chest, "waist": waist, "hips": hips, "shoulder": shoulder}
    assert service.shape_from(service.ratios(measured), seed("body_shape_rules")) == expected


def test_every_colouring_has_a_season():
    rules = seed("color_season_rules")
    seasons = {
        (u, c, d): service.season_from(rules, u, c, d)
        for u in ("warm", "cool", "neutral")
        for c in ("low", "medium", "high")
        for d in ("fair", "light", "medium", "tan", "deep")
    }
    assert None not in seasons.values()
    assert seasons["warm", "medium", "light"] == "spring"
    assert seasons["warm", "high", "deep"] == "autumn"
    assert seasons["cool", "low", "fair"] == "summer"
    assert seasons["neutral", "high", "medium"] == "winter"
    assert service.season_from(rules, "warm", None, "deep") is None


# --- scoring ---


def _rules(**values) -> PersonalRules:
    profile = BodyProfile(**({"best_colors": [], "avoid_colors": [], "shape": None} | values))
    return PersonalRules.build(profile, seed("fit_rules"))


def test_palette_prefers_best_colours_most_of_all_on_top():
    rules = _rules(best_colors=VALUES["best_colors"], avoid_colors=VALUES["avoid_colors"])
    olive, pale = "olive", "light-blue"
    good = rules.palette([make("shirt", olive), make("jeans", pale)])
    bad = rules.palette([make("shirt", pale), make("jeans", olive)])
    assert good > bad
    assert rules.palette([make("shirt", None)]) == 0.5


def test_body_rules_add_up_and_stay_between_0_and_1():
    rules = _rules(shape="oval")
    skims = make("shirt", "navy", tags={"fit": "regular"})
    clings = make("shirt", "white", tags={"fit": "slim"})
    dark, light = make("pants", "black"), make("pants", "white")
    assert rules.body([skims, dark]) > rules.body([clings, dark]) >= 0
    assert rules.body([skims, dark]) > rules.body([skims, light])
    assert _rules().body([skims]) is None


def test_reasons_never_mention_the_body_or_the_palette():
    items = (make("shirt", "white"), make("pants", "black"), make("shoes", "black"))
    plain, personal = context(), context(personal=_rules(**VALUES | {"shape": "oval"}))
    with_profile = Scorer(personal, list(items)).score(items)
    assert {"palette", "body"} <= with_profile.parts.keys()
    assert Scorer(personal, list(items)).explain(with_profile) == Scorer(
        plain, list(items)
    ).explain(Scorer(plain, list(items)).score(items))


# --- API ---


@pytest.fixture(autouse=True)
def private_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(get_settings(), "private_storage_path", str(tmp_path))
    monkeypatch.setattr(get_settings(), "ai_base_url", LOCAL)
    monkeypatch.setattr(get_settings(), "ai_vision_model", "m")
    return tmp_path


@pytest.fixture(autouse=True)
def jobs(monkeypatch):
    started = []

    async def start(user):
        started.append(user.id)

    monkeypatch.setattr(api, "_start_job", start)
    return started


def _photo() -> bytes:
    image = Image.new("RGB", (60, 120), "tan")
    exif = Image.Exif()
    exif[0x0110] = "SecretPhone"
    exif.get_ifd(0x8825)[2] = (52.0, 31.0, 12.0)
    out = io.BytesIO()
    image.save(out, "JPEG", exif=exif, comment=b"secret note")
    return out.getvalue()


async def _upload(client, headers, kind="face"):
    files = {"image": ("me.jpg", _photo(), "image/jpeg")}
    return await client.post(f"{URL}/photos/{kind}", files=files, headers=headers)


@pytest.mark.asyncio
async def test_measurements_give_ratios_and_keep_unknown_keys(
    client, auth_headers, db_session, test_user
):
    test_user.body_measurements = {"shoe_size": "43", "height": 180}
    await db_session.commit()
    response = await client.put(f"{URL}/measurements", json=MEASURED, headers=auth_headers)
    body = response.json()
    assert response.status_code == 200
    assert body["measurements"] == {"shoe_size": "43", **MEASURED}
    assert body["ratios"]["chest_waist"] == 1.176
    assert body["measured_shape"] == "trapezoid"
    assert body["confirmed_at"] is None

    wrong = await client.put(f"{URL}/measurements", json={"chest": -1}, headers=auth_headers)
    assert wrong.status_code == 422


@pytest.mark.asyncio
async def test_photo_is_private_uncached_and_without_metadata(
    client, auth_headers, private_folder, test_user
):
    assert (await _upload(client, auth_headers)).json()["has_face_photo"] is True
    (stored,) = (private_folder / str(test_user.id)).iterdir()
    assert stored.stat().st_mode & 0o077 == 0
    raw = stored.read_bytes()
    assert b"SecretPhone" not in raw and b"secret note" not in raw
    assert not Image.open(stored).getexif()

    shown = await client.get(f"{URL}/photos/face", headers=auth_headers)
    assert shown.content == raw
    assert "no-store" in shown.headers["cache-control"]
    assert (await client.get(f"{URL}/photos/face")).status_code in (401, 403)
    for path in (f"{test_user.id}/{stored.name}", f"../private/{test_user.id}/{stored.name}"):
        image = await client.get(f"/api/v1/images/{path}", headers=auth_headers)
        assert image.status_code >= 400


@pytest.mark.asyncio
async def test_another_user_sees_only_their_own(client, auth_headers, db_session):
    await _upload(client, auth_headers)
    other = User(
        id=uuid4(),
        external_id=f"other-{uuid4()}",
        email=f"{uuid4()}@example.com",
        display_name="Other",
        is_active=True,
    )
    (identity,) = await add_users_with_identities(db_session, other)
    await db_session.commit()
    headers = {"Authorization": f"Bearer {create_access_token(other.id, identity.id)}"}
    assert (await client.get(f"{URL}/photos/face", headers=headers)).status_code == 404
    assert (await client.get(URL, headers=headers)).json()["has_face_photo"] is False


@pytest.mark.asyncio
async def test_replacing_and_deleting_removes_the_file(
    client, auth_headers, private_folder, test_user
):
    folder = private_folder / str(test_user.id)
    await _upload(client, auth_headers)
    first = next(folder.iterdir()).name
    await _upload(client, auth_headers)
    assert [p.name != first for p in folder.iterdir()] == [True]
    await client.delete(f"{URL}/photos/face", headers=auth_headers)
    assert list(folder.iterdir()) == []
    assert (await client.get(f"{URL}/photos/face", headers=auth_headers)).status_code == 404


@pytest.mark.asyncio
async def test_a_file_that_is_no_photo_is_refused(client, auth_headers):
    files = {"image": ("me.jpg", b"not a photo", "image/jpeg")}
    response = await client.post(f"{URL}/photos/body", files=files, headers=auth_headers)
    assert response.status_code == 400


@pytest.mark.asyncio
async def test_measurements_alone_need_no_ai(client, auth_headers, jobs, monkeypatch):
    monkeypatch.setattr(get_settings(), "ai_base_url", "")
    nothing = await client.post(f"{URL}/analyse", headers=auth_headers)
    assert nothing.json()["error_code"] == "NOTHING_TO_ANALYSE"
    await client.put(f"{URL}/measurements", json=MEASURED, headers=auth_headers)
    body = (await client.post(f"{URL}/analyse", headers=auth_headers)).json()
    assert (body["status"], body["draft"]["shape"], jobs) == ("done", "trapezoid", [])


@pytest.mark.asyncio
async def test_palette_for_traits(client, auth_headers):
    params = {"undertone": "cool", "contrast": "high", "skin_depth": "fair"}
    body = (await client.get(f"{URL}/palette", params=params, headers=auth_headers)).json()
    assert body["season"] == "winter"
    assert (len(body["best_colors"]), len(body["avoid_colors"])) == (12, 6)


# --- the job ---


@pytest.fixture
def ai(monkeypatch):
    """A fake network. Records every host that is contacted."""
    state = {"hosts": [], "replies": [FACE], "up": True, "status": 200}
    real = httpx.AsyncClient

    def handle(request: httpx.Request) -> httpx.Response:
        state["hosts"].append(request.url.host)
        if not state["up"]:
            raise httpx.ConnectError("asleep", request=request)
        if request.url.path.endswith("/models"):
            return httpx.Response(200, json={"data": []})
        if len(state["replies"]) > 1:
            reply = state["replies"].pop(0)
        else:
            reply = state["replies"][0]
        content = reply if isinstance(reply, str) else json.dumps(reply)
        message = {"message": {"content": content}, "finish_reason": "stop"}
        return httpx.Response(state["status"], json={"model": "m", "choices": [message]})

    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **options: real(**options | {"transport": httpx.MockTransport(handle)}),
    )
    monkeypatch.setattr(get_settings(), "ai_max_retries", 1)
    return state


async def _queued(client, headers, *kinds) -> None:
    for kind in kinds:
        await _upload(client, headers, kind)
    response = await client.post(f"{URL}/analyse", headers=headers)
    assert response.json()["status"] == "queued"


async def _profile(db, user) -> BodyProfile:
    return await db.get(BodyProfile, user.id, populate_existing=True)


@pytest.mark.asyncio
async def test_photos_become_a_draft_that_does_not_score_until_confirmed(
    client, auth_headers, db_session, test_user_with_preferences, ai, jobs
):
    user = test_user_with_preferences
    ai["replies"] = [{"shape": "Inverted Triangle"}, "Sure! " + json.dumps(FACE)]
    await _queued(client, auth_headers, "body", "face")
    assert jobs == [user.id]
    assert await service.run_analysis(db_session, user.id) == "done"

    body = (await client.get(URL, headers=auth_headers)).json()
    assert body["draft"]["shape"] == "inverted_triangle"
    assert body["draft"]["skin_depth"] == "medium"
    assert (body["draft_season"], len(body["draft"]["best_colors"])) == ("autumn", 12)
    assert body["values"]["shape"] is None
    loaded = await load_context(db_session, user, "office", weather())
    assert loaded.personal is None

    body = (await client.put(URL, json=body["draft"], headers=auth_headers)).json()
    assert (body["season"], body["draft"]) == ("autumn", None)
    assert body["confirmed_at"]
    loaded = await load_context(db_session, user, "office", weather())
    assert len(loaded.personal.best) == 12 and loaded.personal.fit_rules


@pytest.mark.asyncio
async def test_photos_never_reach_a_cloud_endpoint(
    client, auth_headers, db_session, test_user_with_preferences, ai
):
    user = test_user_with_preferences
    preferences = await db_session.scalar(
        select(UserPreference).where(UserPreference.user_id == user.id)
    )
    preferences.ai_endpoints = [
        {
            "name": "cloud",
            "url": "https://ollama.com/v1",
            "vision_model": "m",
            "text_model": "m",
            "enabled": True,
        }
    ]
    await db_session.commit()
    await _queued(client, auth_headers, "face")
    assert await service.run_analysis(db_session, user.id) == "done"
    assert set(ai["hosts"]) == {"192.168.2.111"}

    ai["hosts"].clear()
    get_settings().ai_base_url = "https://ollama.com/v1"
    await _queued(client, auth_headers, "face")
    assert await service.run_analysis(db_session, user.id) == "failed"
    assert (await _profile(db_session, user)).error_code == "AI_LOCAL_ONLY"
    assert ai["hosts"] == []


@pytest.mark.asyncio
async def test_offline_waits_with_growing_gaps_then_finishes(
    client, auth_headers, db_session, test_user, ai
):
    ai["up"] = False
    await _queued(client, auth_headers, "face")
    gaps = []
    for _ in range(6):
        assert await service.run_analysis(db_session, test_user.id) == "waiting"
        profile = await _profile(db_session, test_user)
        gaps.append(round((profile.next_try_at - datetime.now(UTC)).total_seconds() / 60))
        assert await service.run_analysis(db_session, test_user.id) is None
        assert await service.due_profiles(db_session) == []
        profile.next_try_at = datetime.now(UTC) - timedelta(seconds=1)
        await db_session.commit()
        assert await service.due_profiles(db_session) == [test_user.id]
    assert gaps == [5, 10, 20, 40, 60, 60]
    ai["up"] = True
    assert await service.run_analysis(db_session, test_user.id) == "done"


@pytest.mark.asyncio
async def test_an_unreadable_answer_is_asked_again_once(
    client, auth_headers, db_session, test_user, ai
):
    ai["replies"] = ["no idea", FACE]
    await _queued(client, auth_headers, "face")
    assert await service.run_analysis(db_session, test_user.id) == "done"
    ai["replies"] = [{"skin_depth": "green", "undertone": "warm", "contrast": "low"}]
    await _queued(client, auth_headers, "face")
    assert await service.run_analysis(db_session, test_user.id) == "failed"
    assert (await _profile(db_session, test_user)).error_code == "AI_RESPONSE_UNUSABLE"


@pytest.mark.asyncio
async def test_a_photo_deleted_meanwhile_drops_the_result(
    client, auth_headers, db_session, test_user, ai, monkeypatch
):
    await _queued(client, auth_headers, "face")
    real = AIService._preprocess_image

    async def delete_during(service_, path, prompt, schema):
        real(service_, path)
        await client.delete(f"{URL}/photos/face", headers=auth_headers)
        return schema(**FACE)

    monkeypatch.setattr(service, "read_photo", delete_during)
    assert await service.run_analysis(db_session, test_user.id) is None
    profile = await _profile(db_session, test_user)
    assert (profile.status, profile.draft) == ("idle", None)


@pytest.mark.asyncio
async def test_migration_down_and_up(db_session):
    async with migration_downgrade(db_session, "f1a2b3c4d5e7"):
        assert await db_session.scalar(text("SELECT to_regclass('body_profiles')")) is None
    assert await db_session.scalar(text("SELECT count(*) FROM color_palettes")) == 4
    assert (await db_session.scalars(select(BodyProfile))).all() == []
