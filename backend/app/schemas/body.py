"""FORK: body profile requests and responses (spec §6)."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, StringConstraints

Shape = Literal["inverted_triangle", "trapezoid", "rectangle", "triangle", "oval"]
Depth = Literal["fair", "light", "medium", "tan", "deep"]
Undertone = Literal["warm", "cool", "neutral"]
Contrast = Literal["low", "medium", "high"]
PhotoKind = Literal["face", "body"]

Centimetres = Annotated[float, Field(gt=0, le=300)]


class Measurements(BaseModel):
    """In cm, apart from the weight in kg and the sizes. Also what `users.body_measurements` holds."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    height: Centimetres | None = None
    weight: Annotated[float, Field(gt=0, le=400)] | None = None
    neck: Centimetres | None = None
    shoulder: Centimetres | None = None
    chest: Centimetres | None = None
    waist: Centimetres | None = None
    hips: Centimetres | None = None
    sleeve: Centimetres | None = None
    inseam: Centimetres | None = None
    shoe_size_eu: Annotated[float, Field(ge=15, le=60)] | None = None
    shoe_size_uk: Annotated[float, Field(ge=0, le=25)] | None = None
    # Upstream's free-text sizes
    shirt_size: Annotated[str, Field(max_length=20)] | None = None
    pants_size: Annotated[str, Field(max_length=20)] | None = None


class NamedColor(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]
    hex: Annotated[str, StringConstraints(to_lower=True, pattern=r"^#[0-9a-fA-F]{6}$")]


class ProfileValues(BaseModel):
    """What is confirmed, and what a draft holds."""

    model_config = ConfigDict(extra="forbid")

    shape: Shape | None = None
    skin_depth: Depth | None = None
    undertone: Undertone | None = None
    contrast: Contrast | None = None
    best_colors: list[NamedColor] = Field(default_factory=list, max_length=24)
    avoid_colors: list[NamedColor] = Field(default_factory=list, max_length=24)


class PaletteResponse(BaseModel):
    season: str
    best_colors: list[NamedColor]
    avoid_colors: list[NamedColor]


class FitAdvice(BaseModel):
    shape: str
    advice: str
    good: bool


class BodyProfileResponse(BaseModel):
    measurements: dict
    ratios: dict[str, float]
    measured_shape: str | None
    values: ProfileValues
    season: str | None
    confirmed_at: datetime | None
    draft: ProfileValues | None
    draft_season: str | None
    status: str
    error_code: str | None
    next_try_at: datetime | None
    has_face_photo: bool
    has_body_photo: bool
    advice: list[FitAdvice]


def _word(value: object) -> object:
    return (
        value.strip().lower().replace(" ", "_").replace("-", "_")
        if isinstance(value, str)
        else value
    )


class FaceReading(BaseModel):
    """The vision model's answer about the face photo."""

    skin_depth: Annotated[Depth, BeforeValidator(_word)]
    undertone: Annotated[Undertone, BeforeValidator(_word)]
    contrast: Annotated[Contrast, BeforeValidator(_word)]


class BodyReading(BaseModel):
    shape: Annotated[Shape, BeforeValidator(_word)]
