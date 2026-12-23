"""Where the offers come from. SerpApi's Google Shopping now; Apify could be added later.

A provider is given a text phrase and a market, nothing else: no photo, no size, no price and
nothing about the user.
"""

import logging
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Protocol
from urllib.parse import urlsplit

import httpx

from app.utils.errors import Coded

logger = logging.getLogger(__name__)

TIMEOUT_S = 25
SERPAPI_URL = "https://serpapi.com/search.json"
_KEY_IN_URL = re.compile(r"(api_key=)[^&\s'\"]+")


class _HideKey(logging.Filter):
    """httpx logs every URL it asks, and SerpApi wants the key in the URL."""

    def filter(self, record: logging.LogRecord) -> bool:
        text = record.getMessage()
        if "api_key=" in text:
            record.msg, record.args = _KEY_IN_URL.sub(r"\1***", text), ()
        return True


for _name in ("httpx", "httpcore"):
    logging.getLogger(_name).addFilter(_HideKey())


@dataclass(frozen=True)
class Market:
    country: str
    gl: str
    hl: str
    currency: str
    google_domain: str


MARKETS = {
    "DE": Market("DE", "de", "de", "EUR", "google.de"),
    "IN": Market("IN", "in", "en", "INR", "google.co.in"),
}


@dataclass(frozen=True)
class Offer:
    title: str
    store: str
    price: float | None
    # EUR, INR, USD, GBP, or None when the price text shows no known currency
    currency: str | None
    link: str
    thumbnail: str | None

    def as_dict(self) -> dict:
        return asdict(self)


class PriceSearchError(Coded, RuntimeError):
    code = "PRICE_SEARCH_FAILED"


class PriceSearchProvider(Protocol):
    name: str

    async def search(self, phrase: str, market: Market) -> list[Offer]: ...


_SYMBOLS = (("₹", "INR"), ("€", "EUR"), ("£", "GBP"), ("$", "USD"))
_CODES = re.compile(r"\b(EUR|INR|USD|GBP|Rs)\b\.?", re.IGNORECASE)


def currency_of(price_text: str) -> str | None:
    for symbol, code in _SYMBOLS:
        if symbol in price_text:
            return code
    found = _CODES.search(price_text)
    if found:
        word = found.group(1).upper()
        return "INR" if word == "RS" else word
    return None


def _web(url: object) -> str | None:
    """Only plain web links reach the page."""
    if not isinstance(url, str):
        return None
    parts = urlsplit(url)
    return url if parts.scheme in ("http", "https") and parts.netloc else None


def _offer(raw: dict) -> Offer | None:
    link = _web(raw.get("link")) or _web(raw.get("product_link"))
    title = raw.get("title")
    if not link or not isinstance(title, str) or not title.strip():
        return None
    price_text = str(raw.get("price") or "")
    extracted = raw.get("extracted_price")
    price = float(extracted) if isinstance(extracted, int | float) and extracted >= 0 else None
    return Offer(
        title=title.strip()[:300],
        store=str(raw.get("source") or "").strip()[:100],
        price=price,
        currency=currency_of(price_text),
        link=link,
        thumbnail=_web(raw.get("thumbnail")),
    )


class SerpApiShopping:
    name = "serpapi"

    def __init__(
        self, api_key: str, client: Callable[[], httpx.AsyncClient] | None = None
    ) -> None:
        self._key = api_key
        self._client = client or (lambda: httpx.AsyncClient(timeout=TIMEOUT_S))

    def params(self, phrase: str, market: Market) -> dict[str, str]:
        return {
            "engine": "google_shopping",
            "q": phrase,
            "gl": market.gl,
            "hl": market.hl,
            "google_domain": market.google_domain,
            "api_key": self._key,
        }

    async def search(self, phrase: str, market: Market) -> list[Offer]:
        try:
            async with self._client() as client:
                response = await client.get(SERPAPI_URL, params=self.params(phrase, market))
        except httpx.HTTPError as e:
            # The message of an httpx error holds the URL, and with it the key.
            logger.warning("Price search did not answer: %s", type(e).__name__)
            raise PriceSearchError("The price search did not answer") from None
        try:
            body = response.json()
        except ValueError:
            body = {}
        if response.status_code != 200 or not isinstance(body, dict) or body.get("error"):
            # SerpApi says "Google hasn't returned any results" with a 200 as well.
            if response.status_code == 200 and "returned any results" in str(body.get("error")):
                return []
            logger.warning("Price search refused the request: HTTP %s", response.status_code)
            raise PriceSearchError("The price search refused the request")
        offers = (_offer(raw) for raw in body.get("shopping_results") or [] if isinstance(raw, dict))
        return [offer for offer in offers if offer is not None]
