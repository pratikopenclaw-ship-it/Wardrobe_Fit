"""FORK: gap report, reuse list, essentials and stores (spec §8 to §10)."""

from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.schemas.item import ItemResponse
from app.schemas.wardrobe import ColorFamilyList, TypeList
from app.utils.garment_vocabulary import FORMALITY, PATTERNS

Country = Literal["DE", "IN"]
StoreCategory = Literal["western", "ethnic", "footwear"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


def _known(allowed: tuple[str, ...]):
    def check(value: str) -> str:
        if value not in allowed:
            raise ValueError(f"Unknown value: {value}")
        return value

    return AfterValidator(check)


def _search_url(value: str) -> str:
    """https only, and the search words may only go into the path or the query."""
    parts = urlsplit(value)
    if parts.scheme != "https" or not parts.hostname or "{query}" in parts.netloc:
        raise ValueError("The address must start with https://")
    if value.count("{query}") != 1:
        raise ValueError("The address must contain {query} once")
    return value


Formality = Annotated[str, _known(FORMALITY)]
Pattern = Annotated[str, _known(PATTERNS)]
SearchUrl = Annotated[
    str, StringConstraints(strip_whitespace=True, max_length=500), AfterValidator(_search_url)
]


class ShopLinkResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    name: str
    country: str
    url: str


class OccasionCoverage(BaseModel):
    key: str
    name: str
    outfits: int
    is_low: bool
    has_shoes: bool


class GapResponse(BaseModel):
    key: str
    source: Literal["essential", "palette"]
    kind: Literal["clothes", "shoes", "accessory"]
    name: str
    type: str
    color: str | None
    color_name: str | None
    outfits: int | None
    by_occasion: dict[str, int]
    avoid_color: bool
    links: list[ShopLinkResponse]


class GapReport(BaseModel):
    region: str
    item_count: int
    # False until the body profile is confirmed, so there is no palette to compare with.
    has_palette: bool
    coverage_min: int
    occasions: list[OccasionCoverage]
    gaps: list[GapResponse]


class Rescue(BaseModel):
    key: str
    source: Literal["essential", "palette"]
    name: str
    color_name: str | None
    outfits: int


class ReuseCandidate(BaseModel):
    item: ItemResponse
    outfits: int
    idle_days: int | None
    avoid_color: bool
    rescue: list[Rescue]


class ReuseResponse(BaseModel):
    snooze_days: int
    candidates: list[ReuseCandidate]
    sent: list[ItemResponse]


class ReuseResult(BaseModel):
    item_id: UUID


class EssentialFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    types: Annotated[TypeList, Field(min_length=1)]
    subtype: Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)] | None = None
    colors: ColorFamilyList = Field(default_factory=list)
    pattern: Pattern | None = None
    formality: Formality = "smart-casual"
    is_active: bool = True


class EssentialUpdate(EssentialFields):
    name: Name | None = None
    types: Annotated[TypeList, Field(min_length=1)] | None = None
    colors: ColorFamilyList | None = None
    formality: Formality | None = None
    is_active: bool | None = None


class EssentialResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    name: str
    types: list[str]
    subtype: str | None
    colors: list[str]
    pattern: str | None
    formality: str
    position: int
    is_active: bool


class StoreFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Name
    country: Country
    search_url: SearchUrl
    categories: list[StoreCategory] = Field(min_length=1)
    is_active: bool = True


class StoreUpdate(StoreFields):
    name: Name | None = None
    country: Country | None = None
    search_url: SearchUrl | None = None
    categories: list[StoreCategory] | None = Field(None, min_length=1)
    is_active: bool | None = None


class StoreResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    name: str
    country: str
    search_url: str
    categories: list[str]
    position: int
    is_active: bool
