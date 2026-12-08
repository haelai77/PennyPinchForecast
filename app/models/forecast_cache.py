"""The `forecast_cache` table: the latest forecast per currency and length."""

from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class ForecastCache(Base):
    """A computed GET /forecast response. It is only valid for the data it was computed from:
    `data_version` is the newest connection change at the time, and every sync changes it."""

    __tablename__ = "forecast_cache"

    currency: Mapped[str] = mapped_column(String(3), primary_key=True)
    days: Mapped[int] = mapped_column(Integer, primary_key=True)
    data_version: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    result: Mapped[dict[str, Any]] = mapped_column(JSONB)
    computed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
