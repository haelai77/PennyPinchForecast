"""GET /forecast: the predicted end-of-day total across accounts for the coming days.

Logged-out visitors get its shape from GET /public/preview instead.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.schemas.forecast import ForecastOut
from app.services.forecast import (
    DEFAULT_CURRENCY,
    DEFAULT_DAYS,
    NoForecastData,
    cached_forecast,
)

router = APIRouter(tags=["Forecast"])


@router.get("/forecast")
async def forecast(
    session: Annotated[AsyncSession, Depends(get_session)],
    days: Annotated[int, Query(ge=1, le=90)] = DEFAULT_DAYS,
    currency: Annotated[str, Query(pattern=r"^[A-Z]{3}$")] = DEFAULT_CURRENCY,
) -> ForecastOut:
    """Daily predicted balances, the recurring payments behind them, and the lowest point.

    Served from the cache until the next sync; the first request after one computes it.
    """
    try:
        return await cached_forecast(session, days, currency)
    except NoForecastData as exc:
        raise HTTPException(404, str(exc)) from exc
