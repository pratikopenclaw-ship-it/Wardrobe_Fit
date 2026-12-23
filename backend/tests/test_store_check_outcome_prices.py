"""Phase 4b: what became of a shop check, its price, and "find it cheaper online"."""

import logging
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select, update

from app.config import get_settings
from app.models.price_search import PriceSearchCache, PriceSearchUsage
from app.models.store_check import StoreCheck
from app.models.wardrobe import WardrobeSettings
from app.services.price_search import phrase as phrases
from app.services.price_search import service as price_search
from app.services.price_search.provider import currency_of
from app.services.private_photos import photo_path
from tests.test_store_checks import (  # noqa: F401 (fixtures)
    _HttpxWith,
    call,
    check,
    network,
    photo,
)

KEY = "serp-secret-4b"
SEARCH = "/price-search"


class FakeSerpApi:
    """Records what reaches the provider and answers like Google Shopping."""

    def __init__(self):
        self.seen: list[httpx.Request] = []
        self.status = 200
        self.down = False
        self.results = [
            offer("Chino slim beige", "Zalando", "29,99 €", 29.99),
            offer("Chino Herren", "Some Shop", "€19.99", 19.99),
            offer("Slim chinos", "ABOUT YOU", "€59.95", 59.95),
            offer("US chinos", "Far Away", "$15.00", 15.0),
            offer("No price", "Odd", "", None),
            {"title": "Bad link", "source": "X", "price": "€1", "link": "javascript:alert(1)"},
        ]

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        if self.down:
            raise httpx.ConnectError(f"no route to {request.url}", request=request)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": "Invalid API key."})
        return httpx.Response(200, json={"shopping_results": self.results})

    def params(self, n=-1) -> dict[str, str]:
        return {k: v[0] for k, v in parse_qs(self.seen[n].url.query.decode()).items()}


def offer(title, store, price, extracted):
    return {
        "title": title, "source": store, "price": price, "extracted_price": extracted,
        "product_link": f"https://www.google.de/shopping/product/{title.replace(' ', '')}",
        "thumbnail": "https://encrypted-tbn0.gstatic.com/shopping?q=1",
    }  # fmt: skip


@pytest.fixture
def serp(monkeypatch, network) -> FakeSerpApi:
    fake = FakeSerpApi()
    real = httpx.AsyncClient

    def client(**kwargs):
        return real(transport=httpx.MockTransport(fake.handle), **kwargs)

    monkeypatch.setattr("app.services.price_search.provider.httpx", _HttpxWith(client))
    monkeypatch.setattr(get_settings(), "serpapi_api_key", SecretStr(KEY))
    return fake


@pytest.fixture
async def clean_budget(db_session):
    # The budget and the cache are shared by every user, so each test starts empty.
    for table in (PriceSearchUsage, PriceSearchCache):
        await db_session.execute(table.__table__.delete())
    await db_session.commit()


pytestmark = pytest.mark.usefixtures("clean_budget")


# --- outcome ---


async def test_not_bought_keeps_the_check_with_a_reason(check, call):
    found = await check(price="49.95")
    assert found["outcome"] == "open"
    body = {"outcome": "not_bought", "reason": "other", "note": "  wrong shade  "}
    marked = await call("POST", f"/{found['id']}/outcome", json=body)
    assert (marked["outcome"], marked["outcome_reason"], marked["outcome_note"]) == (
        "not_bought", "other", "wrong shade",
    )  # fmt: skip
    assert [c["id"] for c in await call("GET", params={"outcome": "not_bought"})] == [found["id"]]
    assert await call("GET", params={"outcome": "open"}) == []

    reopened = await call("POST", f"/{found['id']}/outcome", json={"outcome": "open"})
    assert (reopened["outcome"], reopened["outcome_reason"], reopened["outcome_note"]) == (
        "open", None, None,
    )  # fmt: skip


@pytest.mark.parametrize(
    "body",
    [
        {"outcome": "open", "reason": "too_expensive"},
        {"outcome": "bought"},
        {"outcome": "not_bought", "reason": "too_ugly"},
        {"outcome": "not_bought", "note": "x" * 201},
    ],
)
async def test_outcomes_that_make_no_sense_are_refused(check, call, body):
    found = await check()
    await call("POST", f"/{found['id']}/outcome", expected=422, json=body)


async def test_a_check_that_was_not_bought_can_still_be_bought(check, call):
    found = await check()
    await call("POST", f"/{found['id']}/outcome", json={"outcome": "not_bought"})
    bought = await call("POST", f"/{found['id']}/buy")
    assert (bought["outcome"], bought["outcome_reason"]) == ("bought", None)
    assert bought["item_id"]
    assert [c["id"] for c in await call("GET", params={"outcome": "bought"})] == [found["id"]]
    # Bought stays bought.
    await call(
        "POST", f"/{found['id']}/outcome", expected=409, json={"outcome": "not_bought"}
    )


async def test_cancel_removes_the_check_and_its_photo(check, call, db_session, test_user):
    found = await check()
    name = await db_session.scalar(select(StoreCheck.photo).where(StoreCheck.id == found["id"]))
    assert photo_path(test_user.id, name).is_file()
    await call("DELETE", f"/{found['id']}", expected=204)
    await call("GET", f"/{found['id']}", expected=404)
    assert not photo_path(test_user.id, name).exists()


async def test_the_list_filter_takes_only_known_outcomes(call, network):
    await call("GET", expected=422, params={"outcome": "maybe"})


# --- price box ---


async def test_a_price_added_after_the_verdict_gives_the_cost_per_wear(check, call):
    found = await check()
    assert (found["price"], found["currency"], found["result"]["cost_per_wear"]) == (
        None, "EUR", None,
    )  # fmt: skip
    priced = await call("PATCH", f"/{found['id']}", json={"price": "60"})
    assert priced["price"] == 60
    assert priced["result"]["cost_per_wear"] is not None
    changed = await call("PATCH", f"/{found['id']}", json={"price": "30"})
    assert changed["result"]["cost_per_wear"] < priced["result"]["cost_per_wear"]


async def test_the_currency_follows_the_region(check, db_session, test_user):
    db_session.add(WardrobeSettings(user_id=test_user.id, region="IN"))
    await db_session.commit()
    assert (await check(price="1999"))["currency"] == "INR"


# --- the phrase ---


def test_the_phrase_is_made_of_garment_words():
    tags = {
        "type": "pants", "subtype": "chinos", "primary_color": "navy", "material": "cotton",
        "tags": {"fit": "slim"}, "size": "32", "colors": [{"hex": "#000080"}],
    }  # fmt: skip
    assert phrases.suggest("IN", tags) == "navy slim fit cotton chinos men"
    assert phrases.suggest("DE", tags) == "Herren Chino dunkelblau Slim Fit Baumwolle"
    assert phrases.suggest("IN", {"type": "shirt"}) == "shirt men"
    assert phrases.suggest("DE", {"type": "unknown"}) == ""


def test_phrases_compare_without_case_and_spaces():
    assert phrases.same("  Navy  CHINOS men", "navy chinos men")
    assert not phrases.same("navy chinos", "navy chinos men")


@pytest.mark.parametrize(
    ("text", "code"),
    [("29,99 €", "EUR"), ("€19.99", "EUR"), ("₹1,299", "INR"), ("Rs. 999", "INR"),
     ("$15.00", "USD"), ("£12", "GBP"), ("15.00", None), ("", None)],
)  # fmt: skip
def test_the_currency_is_read_from_the_price_text(text, code):
    assert currency_of(text) == code


async def test_the_state_says_what_would_be_searched(check, call, serp):
    found = await check()
    state = await call("GET", f"/{found['id']}{SEARCH}")
    assert state == {
        "available": True,
        "suggested": "Herren Chino beige Slim Fit Baumwolle",
        "needs_own_words": False,
        "last": None,
    }
    assert serp.seen == []


# --- privacy ---


async def test_only_the_words_and_the_country_reach_the_provider(check, call, serp, test_user):
    found = await check(price="49.95", size="W32 L34")
    words = "beige slim chinos men"
    await call("POST", f"/{found['id']}{SEARCH}", json={"phrase": words})
    (request,) = serp.seen
    assert (request.method, request.url.host, request.content) == ("GET", "serpapi.com", b"")
    assert serp.params() == {
        "engine": "google_shopping", "q": words, "gl": "de", "hl": "de",
        "google_domain": "google.de", "api_key": KEY,
    }  # fmt: skip
    sent = str(request.url) + str(dict(request.headers))
    for private in ("49.95", "W32", str(test_user.id), test_user.email, found["id"], ".jpg"):
        assert private not in sent
    assert "cookie" not in {name.lower() for name in request.headers}


async def test_a_photo_of_me_is_only_searched_with_my_own_words(check, call, serp):
    found = await check(shows_me=True)
    state = await call("GET", f"/{found['id']}{SEARCH}")
    assert state["needs_own_words"] is True
    for same in (state["suggested"], f"  {state['suggested'].upper()} "):
        refused = await call(
            "POST", f"/{found['id']}{SEARCH}", expected=409, json={"phrase": same}
        )
        assert refused["error_code"] == "PRICE_SEARCH_EDIT_PHRASE"
    assert serp.seen == []
    await call("POST", f"/{found['id']}{SEARCH}", json={"phrase": "beige chinos"})
    assert serp.params()["q"] == "beige chinos"


async def test_the_key_never_reaches_logs_or_answers(check, call, serp, caplog):
    caplog.set_level(logging.DEBUG)
    found = await check()
    ok = await call("POST", f"/{found['id']}{SEARCH}", json={"phrase": "beige chinos"})
    serp.down = True
    down = await call("POST", f"/{found['id']}{SEARCH}", expected=502, json={"phrase": "navy"})
    serp.down, serp.status = False, 401
    refused = await call("POST", f"/{found['id']}{SEARCH}", expected=502, json={"phrase": "red"})
    assert down["error_code"] == refused["error_code"] == "PRICE_SEARCH_FAILED"
    state = await call("GET", f"/{found['id']}{SEARCH}")
    usage = await call("GET", SEARCH)
    assert len(serp.seen) == 3
    for text in (caplog.text, str(ok), str(down), str(refused), str(state), str(usage)):
        assert KEY not in text


# --- results ---


async def test_offers_are_sorted_trusted_first_and_compared_with_my_price(check, call, serp):
    found = await check(price="49.95")
    view = await call("POST", f"/{found['id']}{SEARCH}", json={"phrase": "beige chinos"})
    assert [(o["store"], o["price"]) for o in view["trusted"]] == [
        ("Zalando", 29.99), ("ABOUT YOU", 59.95),
    ]  # fmt: skip
    assert [(o["store"], o["trusted"]) for o in view["others"]] == [("Some Shop", False)]
    # Dollars, no price, and a link that is not a web page are left out.
    assert view["dropped"] == 2
    assert (view["currency"], view["your_price"], view["cheaper"], view["cheapest"]) == (
        "EUR", 49.95, 2, 19.99,
    )  # fmt: skip
    assert view["from_cache"] is False
    # Opening the check again shows the same offers without a new search.
    assert (await call("GET", f"/{found['id']}{SEARCH}"))["last"]["trusted"] == view["trusted"]
    assert len(serp.seen) == 1


async def test_no_price_means_no_comparison(check, call, serp):
    found = await check()
    view = await call("POST", f"/{found['id']}{SEARCH}", json={"phrase": "beige chinos"})
    assert (view["your_price"], view["cheaper"]) == (None, None)
    # A price added later is compared with what was found.
    await call("PATCH", f"/{found['id']}", json={"price": "10"})
    last = (await call("GET", f"/{found['id']}{SEARCH}"))["last"]
    assert (last["your_price"], last["cheaper"]) == (10, 0)


async def test_indian_offers_for_the_indian_region(check, call, serp, db_session, test_user):
    db_session.add(WardrobeSettings(user_id=test_user.id, region="IN"))
    await db_session.commit()
    serp.results = [
        offer("Chinos", "Myntra", "₹1,299", 1299), offer("Chinos", "Zalando", "€29", 29),
    ]  # fmt: skip
    found = await check(price="1999")
    view = await call("POST", f"/{found['id']}{SEARCH}", json={"phrase": "beige chinos men"})
    assert (serp.params()["gl"], serp.params()["hl"]) == ("in", "en")
    assert [o["store"] for o in view["trusted"]] == ["Myntra"]
    assert (view["others"], view["dropped"], view["cheaper"]) == ([], 1, 1)


# --- budget and cache ---


async def test_a_repeat_within_a_day_costs_no_search(check, call, serp):
    first, second = await check(), await check()
    await call("POST", f"/{first['id']}{SEARCH}", json={"phrase": "Beige chinos"})
    again = await call("POST", f"/{second['id']}{SEARCH}", json={"phrase": " beige  CHINOS "})
    assert again["from_cache"] is True
    assert len(serp.seen) == 1
    assert (await call("GET", SEARCH))["used"] == 1


async def test_an_old_answer_is_asked_again(check, call, serp, db_session):
    found = await check()
    await call("POST", f"/{found['id']}{SEARCH}", json={"phrase": "beige chinos"})
    await db_session.execute(
        update(PriceSearchCache).values(fetched_at=datetime.now(UTC) - timedelta(hours=25))
    )
    await db_session.commit()
    await call("POST", f"/{found['id']}{SEARCH}", json={"phrase": "beige chinos"})
    assert len(serp.seen) == 2


async def test_searches_stop_at_the_monthly_limit(check, call, serp, monkeypatch):
    monkeypatch.setattr(get_settings(), "price_search_monthly_limit", 2)
    found = await check()
    for words in ("one", "two"):
        await call("POST", f"/{found['id']}{SEARCH}", json={"phrase": words})
    stopped = await call("POST", f"/{found['id']}{SEARCH}", expected=429, json={"phrase": "x"})
    assert (stopped["error_code"], stopped["params"]) == (
        "PRICE_SEARCH_LIMIT_REACHED", {"limit": 2},
    )  # fmt: skip
    assert len(serp.seen) == 2
    # Words searched before still answer from the cache.
    assert (await call("POST", f"/{found['id']}{SEARCH}", json={"phrase": "one"}))["from_cache"]
    assert await call("GET", SEARCH) == {
        "available": True, "used": 2, "limit": 2, "month": price_search.this_month().isoformat(),
    }  # fmt: skip


async def test_the_default_limit_leaves_room_below_the_free_plan():
    assert get_settings().price_search_monthly_limit == 230


async def test_a_failed_search_is_not_counted(check, call, serp):
    found = await check()
    serp.status = 500
    await call("POST", f"/{found['id']}{SEARCH}", expected=502, json={"phrase": "beige"})
    serp.status = 200
    await call("POST", f"/{found['id']}{SEARCH}", json={"phrase": "beige"})
    assert (await call("GET", SEARCH))["used"] == 1
    assert len(serp.seen) == 2


# --- without the key ---


async def test_without_a_key_nothing_is_searched(check, call, network, monkeypatch):
    monkeypatch.setattr(get_settings(), "serpapi_api_key", None)
    found = await check()
    assert (await call("GET", SEARCH))["available"] is False
    assert (await call("GET", f"/{found['id']}{SEARCH}"))["available"] is False
    off = await call("POST", f"/{found['id']}{SEARCH}", expected=409, json={"phrase": "beige"})
    assert off["error_code"] == "PRICE_SEARCH_OFF"
    monkeypatch.setattr(get_settings(), "serpapi_api_key", SecretStr("  "))
    assert (await call("GET", SEARCH))["available"] is False
