"""FORK: in-store checks (spec §11)."""

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.schemas.item import ItemResponse
from app.schemas.shopping import Formality, Pattern, _known
from app.utils.garment_vocabulary import COLORS, FITS, TYPES

Price = Annotated[Decimal, Field(ge=0, lt=10**8, max_digits=10, decimal_places=2)]
Size = Annotated[str, StringConstraints(strip_whitespace=True, max_length=32)]


class CheckTags(BaseModel):
    """What the user says the item is. Null means "not sure"."""

    model_config = ConfigDict(extra="forbid")

    type: Annotated[str, _known(TYPES)]
    primary_color: Annotated[str, _known(COLORS)]
    pattern: Pattern | None = None
    formality: Formality | None = None
    fit: Annotated[str, _known(FITS)] | None = None


class CheckUpdate(BaseModel):
    """Only the fields that are sent change. A null price or size removes it."""

    model_config = ConfigDict(extra="forbid")

    tags: CheckTags | None = None
    price: Price | None = None
    size: Size | None = None

    @model_validator(mode="after")
    def _something(self) -> "CheckUpdate":
        if not self.model_fields_set:
            raise ValueError("Nothing to change")
        return self


class CheckReason(BaseModel):
    code: str
    good: bool | None
    count: int | None = None
    text: str | None = None


class CheckGap(BaseModel):
    key: str
    source: Literal["essential", "palette"]
    name: str
    color_name: str | None


class CheckFit(BaseModel):
    advice: str
    good: bool


class CheckResult(BaseModel):
    verdict: Literal["buy", "maybe", "skip"]
    reasons: list[CheckReason]
    duplicates: list[ItemResponse]
    outfits: int | None
    by_occasion: dict[str, int]
    palette: Literal["best", "avoid", "neutral", "other"] | None
    fit: list[CheckFit]
    gaps: list[CheckGap]
    wears_per_year: int | None
    cost_per_wear: float | None


class SeenTags(BaseModel):
    type: str | None = None
    primary_color: str | None = None
    pattern: str | None = None
    formality: str | None = None
    fit: str | None = None


class CheckError(BaseModel):
    code: str
    params: dict[str, str | int | float] = {}


class CheckResponse(BaseModel):
    id: UUID
    created_at: datetime
    shows_me: bool
    price: float | None
    currency: str
    size: str | None
    status: Literal["reading", "needs_tags", "done"]
    error: CheckError | None
    engine: Literal["local", "cloud", "rules"] | None
    tags: SeenTags
    result: CheckResult | None
    item_id: UUID | None
