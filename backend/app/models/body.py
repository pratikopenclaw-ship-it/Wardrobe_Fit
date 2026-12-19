"""FORK: the body profile and the rules it is read with (spec §6). Privacy class `personal`."""

import uuid
from datetime import datetime

from sqlalchemy import ARRAY, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class BodyProfile(Base):
    """Scoring reads only a confirmed profile. `draft` is what the last analysis suggested."""

    __tablename__ = "body_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    shape: Mapped[str | None] = mapped_column(String(20))
    skin_depth: Mapped[str | None] = mapped_column(String(10))
    undertone: Mapped[str | None] = mapped_column(String(10))
    contrast: Mapped[str | None] = mapped_column(String(10))
    season: Mapped[str | None] = mapped_column(String(10))
    best_colors: Mapped[list[dict]] = mapped_column(JSONB, default=list, server_default="[]")
    avoid_colors: Mapped[list[dict]] = mapped_column(JSONB, default=list, server_default="[]")
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    draft: Mapped[dict | None] = mapped_column(JSONB)
    # idle, queued, waiting (the local AI is offline), done or failed
    status: Mapped[str] = mapped_column(String(10), default="idle", server_default="idle")
    error_code: Mapped[str | None] = mapped_column(String(50))
    attempts: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    next_try_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # File names inside PRIVATE_STORAGE_PATH/<user_id>/
    face_photo: Mapped[str | None] = mapped_column(String(100))
    body_photo: Mapped[str | None] = mapped_column(String(100))


class BodyShapeRule(Base):
    """The first rule whose limits all hold decides the shape."""

    __tablename__ = "body_shape_rules"

    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    shape: Mapped[str] = mapped_column(String(20), nullable=False)
    chest_waist_min: Mapped[float | None] = mapped_column(Float)
    chest_waist_max: Mapped[float | None] = mapped_column(Float)
    shoulder_waist_min: Mapped[float | None] = mapped_column(Float)
    hip_chest_min: Mapped[float | None] = mapped_column(Float)


class FitRule(Base):
    """A bonus or penalty for garments of one role, and the advice shown for it."""

    __tablename__ = "fit_rules"

    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    shape: Mapped[str] = mapped_column(String(20), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    attribute: Mapped[str] = mapped_column(String(10), nullable=False)
    value: Mapped[str | None] = mapped_column(String(50))
    effect: Mapped[float] = mapped_column(Float, nullable=False)
    advice: Mapped[str] = mapped_column(Text, nullable=False)


class ColorPalette(Base):
    __tablename__ = "color_palettes"

    season: Mapped[str] = mapped_column(String(10), primary_key=True)
    best_colors: Mapped[list[dict]] = mapped_column(JSONB, nullable=False)
    avoid_colors: Mapped[list[dict]] = mapped_column(JSONB, nullable=False)


class ColorSeasonRule(Base):
    """The first match decides the season. No contrast or depths means any."""

    __tablename__ = "color_season_rules"

    position: Mapped[int] = mapped_column(Integer, primary_key=True)
    undertone: Mapped[str] = mapped_column(String(10), nullable=False)
    contrast: Mapped[str | None] = mapped_column(String(10))
    depths: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    season: Mapped[str] = mapped_column(
        String(10), ForeignKey("color_palettes.season"), nullable=False
    )
