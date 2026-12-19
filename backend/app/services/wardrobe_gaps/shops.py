"""Store search links (spec §10). They hold garment and colour words, never anything personal."""

import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from app.models.item import ClothingItem
from app.models.shopping import Store
from app.services.wardrobe_gaps.coverage import is_footwear
from app.utils.wardrobe_vocabulary import category_for

_TERMS = json.loads(
    (Path(__file__).resolve().parents[2] / "data" / "search_terms.json").read_text()
)


@dataclass(frozen=True)
class ShopLink:
    key: str
    name: str
    country: str
    url: str


def search_words(country: str, kind: str, subtype: str | None, color: str | None) -> str:
    """`Herren Chino beige` for Germany, `beige chinos men` for India."""
    terms = _TERMS[country]
    garment = terms["subtypes"].get((subtype or "").lower()) or terms["garments"].get(kind, kind)
    text = terms["pattern"].format(garment=garment, color=terms["colors"].get(color or "", ""))
    return " ".join(text.split())


def store_category(item: ClothingItem) -> str:
    if (category_for(item.type) or "").startswith("ethnic"):
        return "ethnic"
    return "footwear" if is_footwear(item) else "western"


def search_links(stores: Iterable[Store], item: ClothingItem, color: str | None) -> list[ShopLink]:
    category = store_category(item)
    return [
        ShopLink(
            store.key,
            store.name,
            store.country,
            store.search_url.replace(
                "{query}",
                quote(search_words(store.country, item.type, item.subtype, color), safe=""),
            ),
        )
        for store in stores
        if category in store.categories
    ]
