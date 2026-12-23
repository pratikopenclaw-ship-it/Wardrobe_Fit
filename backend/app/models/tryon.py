"""FORK: "See it on me" renders (spec §13 phase 6). Privacy class `personal`."""

import uuid
from datetime import datetime

from sqlalchemy import ARRAY, DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class TryOnRender(Base):
    """One picture of the user in some garments. The key makes it a cache: same photo, same look."""

    __tablename__ = "tryon_renders"
    __table_args__ = (
        UniqueConstraint("user_id", "cache_key", name="uq_tryon_renders_key"),
        UniqueConstraint("user_id", "number", name="uq_tryon_renders_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # The look's number, shown as "Look #12". Counts up per user.
    number: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # The body photo's file name, which changes with every new photo: the photo's version.
    body_photo: Mapped[str] = mapped_column(String(100), nullable=False)
    # Garments in the order they are put on. A store check's photo is "check:<id>".
    garments: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False)
    cache_key: Mapped[str] = mapped_column(String(64), nullable=False)
    # The occasion it was first asked for, used when it is worn from My looks
    occasion: Mapped[str | None] = mapped_column(String(50))
    # Item ids left out of the picture (footwear, accessories), as last asked for
    not_shown: Mapped[list[str]] = mapped_column(ARRAY(String), nullable=False, default=list)

    # queued, waiting (the Mac is away or asleep), done or failed
    status: Mapped[str] = mapped_column(String(10), nullable=False, default="queued")
    error_code: Mapped[str | None] = mapped_column(String(50))
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    next_try_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Relative to STORAGE_PATH: <user_id>/tryon-<hex>.jpg
    image_path: Mapped[str | None] = mapped_column(String(200))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
