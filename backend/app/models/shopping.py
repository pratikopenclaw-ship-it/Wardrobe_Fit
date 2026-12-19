"""FORK: what the gap report compares the wardrobe with, where to shop, and reuse decisions.

Spec §8 to §10.
"""

import uuid
from datetime import date

from sqlalchemy import ARRAY, Boolean, Date, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class Essential(Base):
    """A piece every wardrobe should have. Any of `types` counts; the first one is simulated."""

    __tablename__ = "essentials"

    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    types: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    subtype: Mapped[str | None] = mapped_column(String(50))
    # Empty allows every colour.
    colors: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    pattern: Mapped[str | None] = mapped_column(String(50))
    formality: Mapped[str] = mapped_column(String(50), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class PaletteCategory(Base):
    """A core category in which the best colours should appear, and the colours it makes sense in."""

    __tablename__ = "palette_categories"

    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    types: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    formality: Mapped[str] = mapped_column(String(50), nullable=False)
    colors: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)


class Store(Base):
    __tablename__ = "stores"

    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    country: Mapped[str] = mapped_column(String(2), nullable=False)
    # Holds `{query}`, which is replaced by garment and colour words.
    search_url: Mapped[str] = mapped_column(Text, nullable=False)
    categories: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class ReuseSnooze(Base):
    """The user chose to keep this item, so it stays off the reuse list until this day."""

    __tablename__ = "reuse_snoozes"

    item_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("clothing_items.id", ondelete="CASCADE"),
        primary_key=True,
    )
    until: Mapped[date] = mapped_column(Date, nullable=False)
