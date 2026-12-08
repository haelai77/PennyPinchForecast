"""Cached forecasts: one row per (currency, days), replaced when recomputed. Doesn't commit."""

from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import ForecastCache


async def get_forecast(
    session: AsyncSession, currency: str, days: int, data_version: datetime
) -> dict[str, Any] | None:
    """The stored result, or None if there is none or it was computed from older data."""
    return await session.scalar(
        select(ForecastCache.result).where(
            ForecastCache.currency == currency,
            ForecastCache.days == days,
            ForecastCache.data_version == data_version,
        )
    )


async def put_forecast(
    session: AsyncSession, currency: str, days: int, data_version: datetime, result: dict[str, Any]
) -> None:
    """Store a result, replacing any earlier one for the same currency and length."""
    values = {"data_version": data_version, "result": result, "computed_at": func.now()}
    stmt = insert(ForecastCache).values(currency=currency, days=days, **values)
    await session.execute(
        stmt.on_conflict_do_update(index_elements=["currency", "days"], set_=values)
    )
