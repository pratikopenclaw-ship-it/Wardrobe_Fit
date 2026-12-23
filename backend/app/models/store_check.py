"""FORK: one "should I buy this?" check (spec §11)."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, ForeignKey, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class StoreCheck(Base):
    __tablename__ = "store_checks"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # The user is in the photo, so it never becomes a wardrobe photo. No check photo leaves home.
    shows_me: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # File name inside PRIVATE_STORAGE_PATH/<user_id>/
    photo: Mapped[str] = mapped_column(String(100), nullable=False)
    price: Mapped[Decimal | None] = mapped_column(Numeric(10, 2))
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    size: Mapped[str | None] = mapped_column(String(32))

    # reading, needs_tags (the user has to say what it is) or done
    status: Mapped[str] = mapped_column(String(10), nullable=False)
    # Set while a photo is being read. A reader whose time is no longer here drops its answer.
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Why the AI gave no answer: {code, params}
    error: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    # Who said what the item is: local or rules (the user did, and rules did the rest)
    engine: Mapped[str | None] = mapped_column(String(10))
    # Columns of the item this would become
    tags: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    result: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
    # The wardrobe item, once bought
    item_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("clothing_items.id", ondelete="SET NULL")
    )

    # open, bought or not_bought. Stays "bought" when the item is later removed.
    outcome: Mapped[str] = mapped_column(String(12), nullable=False, default="open")
    # Why it was not bought: too_expensive, didnt_fit, dont_need, found_cheaper or other
    outcome_reason: Mapped[str | None] = mapped_column(String(20))
    outcome_note: Mapped[str | None] = mapped_column(String(200))
    # The last "find it cheaper online" search: phrase, country, offers, when (Phase 4b)
    price_search: Mapped[dict | None] = mapped_column(JSONB(none_as_null=True))
