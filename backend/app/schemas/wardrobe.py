"""FORK: request and response bodies for occasions, wash rules, settings and the laundry."""

from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from app.schemas.item import Care, Category, ItemResponse
from app.utils.garment_vocabulary import COLORS, TYPES


def _one_of(allowed: tuple[str, ...]):
    def check(values: list[str]) -> list[str]:
        unknown = [value for value in values if value not in allowed]
        if unknown:
            raise ValueError(f"Unknown values: {', '.join(unknown)}")
        return list(dict.fromkeys(values))

    return AfterValidator(check)


Level = Annotated[int, Field(ge=1, le=5)]
TypeList = Annotated[list[str], _one_of(TYPES)]
ColorFamilyList = Annotated[list[str], _one_of(COLORS)]


class OccasionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    name: str
    parent: str | None
    formality_min: int
    formality_max: int
    allowed_categories: list[str]
    preferred_categories: list[str]
    excluded_types: list[str]
    preferred_color_families: list[str]
    avoid_color_families: list[str]
    notes: str | None
    position: int
    is_active: bool
    top_repeat_days: int


class OccasionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    formality_min: Level | None = None
    formality_max: Level | None = None
    allowed_categories: list[Category] | None = None
    preferred_categories: list[Category] | None = None
    excluded_types: TypeList | None = None
    preferred_color_families: ColorFamilyList | None = None
    avoid_color_families: ColorFamilyList | None = None
    notes: str | None = Field(None, max_length=500)
    is_active: bool | None = None
    top_repeat_days: int | None = Field(None, ge=0, le=60)


class WashRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category: str | None
    type: str | None
    subtype: str | None
    wear_limit: int
    care: str


class WashRuleUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    wear_limit: int | None = Field(None, ge=0, le=365)
    care: Care | None = None


class ClimateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    key: str
    region: str
    multiplier: float


class WardrobeSettingsResponse(BaseModel):
    region: str
    climates: list[ClimateResponse]


class WardrobeSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    region: Literal["DE", "IN"] | None = None
    # Tunes the active region's climate profile.
    multiplier: Decimal | None = Field(None, gt=0, le=3, decimal_places=2)


class LaundryResponse(BaseModel):
    laundry: list[ItemResponse]
    dry_clean: list[ItemResponse]


class LaundryWashRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    item_ids: list[UUID] = Field(min_length=1, max_length=500)


class LaundrySendRequest(LaundryWashRequest):
    sent: bool = True


class LaundryResult(BaseModel):
    updated: int
