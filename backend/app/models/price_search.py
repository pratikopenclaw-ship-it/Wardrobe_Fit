"""FORK: what "find it cheaper online" spends, and the searches it already made (Phase 4b)."""

from datetime import date, datetime

from sqlalchemy import Date, DateTime, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class PriceSearchUsage(Base):
    """Searches sent to the provider in one month. The free plan has a monthly limit."""

    __tablename__ = "price_search_usage"

    # The first day of the month
    month: Mapped[date] = mapped_column(Date, primary_key=True)
    used: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class PriceSearchCache(Base):
    """The offers found for one phrase in one country, so a repeat costs no search."""

    __tablename__ = "price_search_cache"

    country: Mapped[str] = mapped_column(String(2), primary_key=True)
    # Lower case, single spaces
    phrase: Mapped[str] = mapped_column(String(120), primary_key=True)
    offers: Mapped[list] = mapped_column(JSONB, nullable=False)
    fetched_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
