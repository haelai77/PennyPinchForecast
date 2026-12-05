"""GET /forecast: the predicted end-of-day total across accounts for the coming days."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.schemas.forecast import ForecastOut
from app.services.forecast import NoForecastData, forecast_total

router = APIRouter(tags=["Forecast"])


@router.get("/forecast")
async def forecast(
    session: Annotated[AsyncSession, Depends(get_session)],
    days: Annotated[int, Query(ge=1, le=90)] = 30,
    currency: Annotated[str, Query(pattern=r"^[A-Z]{3}$")] = "GBP",
) -> ForecastOut:
    """Daily predicted balances, the recurring payments behind them, and the lowest point."""
    try:
        return await forecast_total(session, days, currency)
    except NoForecastData as exc:
        raise HTTPException(404, str(exc)) from exc
