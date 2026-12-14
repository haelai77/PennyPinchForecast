"""GET /forecast: the predicted end-of-day total across accounts for the coming days.

GET /forecast-preview (mounted under /api/public, no login): the same forecast's shape only.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.schemas.forecast import ForecastOut, ForecastPreviewOut
from app.services.forecast import (
    DEFAULT_CURRENCY,
    DEFAULT_DAYS,
    NoForecastData,
    cached_forecast,
    to_preview,
)

router = APIRouter(tags=["Forecast"])
public_router = APIRouter(tags=["Public"])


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


@public_router.get("/forecast-preview")
async def forecast_preview(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> ForecastPreviewOut:
    """The default forecast's lines and ranges on a 0–1 scale, for the logged-out chart.

    No parameters: visitors only get the cached default, so they can't make the server compute
    forecasts on demand.
    """
    try:
        return to_preview(await cached_forecast(session, DEFAULT_DAYS, DEFAULT_CURRENCY))
    except NoForecastData as exc:
        raise HTTPException(404, "No forecast yet.") from exc
