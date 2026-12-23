"""The budget, the cache, trusted stores and the comparison with the price in the shop.

The provider gets the phrase and the country only. A check where the user is in the photo is
never searched with the phrase the app made up: the user has to write it.
"""

import re
from datetime import UTC, date, datetime, timedelta

from fastapi import status
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.models.price_search import PriceSearchCache, PriceSearchUsage
from app.models.shopping import Store
from app.models.store_check import StoreCheck
from app.models.user import User
from app.models.wardrobe import WardrobeSettings
from app.services.price_search import phrase as phrases
from app.services.price_search.provider import (
    MARKETS,
    Market,
    PriceSearchError,
    PriceSearchProvider,
    SerpApiShopping,
)
from app.services.wash_rules import DEFAULT_REGION
from app.utils.errors import CodedHTTPException


def get_provider() -> PriceSearchProvider | None:
    key = get_settings().serpapi_api_key
    secret = key.get_secret_value().strip() if key else ""
    return SerpApiShopping(secret) if secret else None


def this_month() -> date:
    return datetime.now(UTC).date().replace(day=1)


async def market_for(db: AsyncSession, user: User) -> Market:
    settings = await db.get(WardrobeSettings, user.id)
    return MARKETS.get(settings.region if settings else DEFAULT_REGION, MARKETS[DEFAULT_REGION])


async def usage(db: AsyncSession) -> dict:
    used = await db.scalar(
        select(PriceSearchUsage.used).where(PriceSearchUsage.month == this_month())
    )
    return {
        "available": get_provider() is not None,
        "used": used or 0,
        "limit": get_settings().price_search_monthly_limit,
        "month": this_month(),
    }


async def _reserve(db: AsyncSession, month: date) -> None:
    """One search from this month's budget."""
    limit = get_settings().price_search_monthly_limit
    stmt = (
        insert(PriceSearchUsage)
        .values(month=month, used=1)
        .on_conflict_do_update(
            index_elements=[PriceSearchUsage.month],
            set_={"used": PriceSearchUsage.used + 1},
            where=PriceSearchUsage.used < limit,
        )
        .returning(PriceSearchUsage.used)
    )
    if limit <= 0 or (await db.execute(stmt)).scalar_one_or_none() is None:
        raise CodedHTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "PRICE_SEARCH_LIMIT_REACHED",
            "This month's price searches are used up",
            {"limit": limit},
        )


async def _release(db: AsyncSession, month: date) -> None:
    """Give back the search a failed request took. Right whether the request commits or not."""
    await db.execute(
        update(PriceSearchUsage)
        .where(PriceSearchUsage.month == month, PriceSearchUsage.used > 0)
        .values(used=PriceSearchUsage.used - 1)
    )


async def _cached(db: AsyncSession, country: str, key: str) -> list[dict] | None:
    hours = get_settings().price_search_cache_hours
    row = await db.get(PriceSearchCache, (country, key), populate_existing=True)
    if row is None or row.fetched_at < datetime.now(UTC) - timedelta(hours=hours):
        return None
    return row.offers


async def _remember(db: AsyncSession, country: str, key: str, offers: list[dict]) -> None:
    stmt = insert(PriceSearchCache).values(
        country=country, phrase=key, offers=offers, fetched_at=datetime.now(UTC)
    )
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=[PriceSearchCache.country, PriceSearchCache.phrase],
            set_={"offers": stmt.excluded.offers, "fetched_at": stmt.excluded.fetched_at},
        )
    )


async def search(db: AsyncSession, user: User, check: StoreCheck, phrase: str) -> None:
    """Find offers for the phrase and keep them on the check."""
    provider = get_provider()
    if provider is None:
        raise CodedHTTPException(
            status.HTTP_409_CONFLICT, "PRICE_SEARCH_OFF", "The price search is not set up"
        )
    market = await market_for(db, user)
    text = phrases.clean(phrase)
    if not text:
        raise CodedHTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "PRICE_SEARCH_NO_PHRASE", "Say what to look for"
        )
    if check.shows_me and phrases.same(text, phrases.suggest(market.country, check.tags)):
        # The tags of a mirror photo stay home unless the user chose the words.
        raise CodedHTTPException(
            status.HTTP_409_CONFLICT,
            "PRICE_SEARCH_EDIT_PHRASE",
            "You are in this photo. Write the search words yourself",
        )
    key = text.casefold()
    offers = await _cached(db, market.country, key)
    from_cache = offers is not None
    if offers is None:
        month = this_month()
        await _reserve(db, month)
        try:
            found = await provider.search(text, market)
        except PriceSearchError as e:
            await _release(db, month)
            raise CodedHTTPException(
                status.HTTP_502_BAD_GATEWAY, "PRICE_SEARCH_FAILED", str(e)
            ) from None
        offers = [offer.as_dict() for offer in found]
        await _remember(db, market.country, key, offers)
    check.price_search = {
        "phrase": text,
        "country": market.country,
        "currency": market.currency,
        "searched_at": datetime.now(UTC).isoformat(),
        "from_cache": from_cache,
        "offers": offers,
    }


_NAME_NOISE = re.compile(r"[^a-z0-9]+")
_DOMAIN = re.compile(r"\.(de|in|com|co\.in)$")


def store_name(name: str) -> str:
    """`Amazon.de` and `amazon.de` and `Amazon` all become `amazon`, `H&M` becomes `hm`."""
    return _NAME_NOISE.sub("", _DOMAIN.sub("", name.strip().casefold()))


async def trusted_names(db: AsyncSession, country: str) -> set[str]:
    stores = await db.scalars(select(Store).where(Store.is_active, Store.country == country))
    return {store_name(store.name) for store in stores} - {""}


def view(check: StoreCheck, trusted: set[str]) -> dict | None:
    """The saved search, sorted by price and compared with the price in the shop."""
    found = check.price_search
    if not found:
        return None
    currency = found["currency"]
    offers = [
        {**offer, "trusted": store_name(offer["store"]) in trusted}
        for offer in found["offers"]
        if offer.get("currency") == currency and offer.get("price") is not None
    ]
    offers.sort(key=lambda offer: (offer["price"], offer["store"]))
    mine = float(check.price) if check.price is not None and check.currency == currency else None
    cheaper = None if mine is None else [o for o in offers if o["price"] < mine]
    return {
        "phrase": found["phrase"],
        "country": found["country"],
        "currency": currency,
        "searched_at": found["searched_at"],
        "from_cache": found.get("from_cache", False),
        "trusted": [o for o in offers if o["trusted"]],
        "others": [o for o in offers if not o["trusted"]],
        "dropped": len(found["offers"]) - len(offers),
        "your_price": mine,
        "cheaper": None if cheaper is None else len(cheaper),
        "cheapest": offers[0]["price"] if offers else None,
    }
