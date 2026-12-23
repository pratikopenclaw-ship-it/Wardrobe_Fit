"""FORK: in-store checks (spec §11)."""

from datetime import date, datetime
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
    engine: Literal["local", "rules"] | None
    tags: SeenTags
    result: CheckResult | None
    item_id: UUID | None
    outcome: Literal["open", "bought", "not_bought"]
    outcome_reason: str | None
    outcome_note: str | None


# --- Phase 4b: outcome and "find it cheaper online" ---

Outcome = Literal["open", "bought", "not_bought"]
Reason = Literal["too_expensive", "didnt_fit", "dont_need", "found_cheaper", "other"]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


class OutcomeUpdate(BaseModel):
    """Not bought, with a reason, or open again. Buying goes through /buy."""

    model_config = ConfigDict(extra="forbid")

    outcome: Literal["open", "not_bought"]
    reason: Reason | None = None
    note: Note | None = None

    @model_validator(mode="after")
    def _reason_only_when_not_bought(self) -> "OutcomeUpdate":
        if self.outcome == "open" and (self.reason or self.note):
            raise ValueError("An open check has no reason")
        return self


class PriceSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phrase: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class PriceOffer(BaseModel):
    title: str
    store: str
    price: float
    currency: str
    link: str
    thumbnail: str | None
    trusted: bool


class PriceSearchView(BaseModel):
    phrase: str
    country: str
    currency: str
    searched_at: datetime
    from_cache: bool
    trusted: list[PriceOffer]
    others: list[PriceOffer]
    # Offers in another currency or without a price, left out
    dropped: int
    your_price: float | None
    cheaper: int | None
    cheapest: float | None


class PriceSearchState(BaseModel):
    available: bool
    suggested: str
    # The user is in the photo, so the suggested words are not sent until they are changed.
    needs_own_words: bool
    last: PriceSearchView | None


class PriceSearchUsageResponse(BaseModel):
    available: bool
    used: int
    limit: int
    month: date
