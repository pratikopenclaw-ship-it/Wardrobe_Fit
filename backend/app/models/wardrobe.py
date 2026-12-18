"""Fork tables: editable occasions, wash rules, climate profiles and per-user wardrobe settings."""

import uuid
from decimal import Decimal

from sqlalchemy import ARRAY, Boolean, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class OccasionRule(Base):
    __tablename__ = "occasions"

    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    parent: Mapped[str | None] = mapped_column(String(50))
    formality_min: Mapped[int] = mapped_column(Integer, nullable=False)
    formality_max: Mapped[int] = mapped_column(Integer, nullable=False)
    allowed_categories: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    preferred_categories: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    excluded_types: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    preferred_color_families: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    avoid_color_families: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class WashRule(Base):
    """Wears before washing for a category or a type. A limit of 0 means never automatic."""

    __tablename__ = "wash_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    category: Mapped[str | None] = mapped_column(String(20))
    type: Mapped[str | None] = mapped_column(String(50))
    subtype: Mapped[str | None] = mapped_column(String(50))
    wear_limit: Mapped[int] = mapped_column(Integer, nullable=False)
    care: Mapped[str] = mapped_column(String(20), nullable=False)


class ClimateProfile(Base):
    __tablename__ = "climate_profiles"

    key: Mapped[str] = mapped_column(String(20), primary_key=True)
    region: Mapped[str] = mapped_column(String(2), nullable=False, unique=True)
    multiplier: Mapped[Decimal] = mapped_column(Numeric(4, 2), nullable=False)


class WardrobeSettings(Base):
    __tablename__ = "wardrobe_settings"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    region: Mapped[str] = mapped_column(String(2), nullable=False, default="DE")
