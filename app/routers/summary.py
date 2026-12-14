"""GET /summary: one month's balances, money in and out, and spending by category."""

from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.schemas.summary import MonthSummary
from app.services.summary import monthly_summary

router = APIRouter(tags=["Summary"])


@router.get("/summary")
async def summary(
    session: Annotated[AsyncSession, Depends(get_session)],
    month: Annotated[
        str | None, Query(pattern=r"^\d{4}-\d{2}$", description="YYYY-MM; default this month")
    ] = None,
) -> MonthSummary:
    """Money in, money out, spending by category and balances for one month, per currency."""
    return await monthly_summary(session, _parse_month(month))


def _parse_month(month: str | None) -> date:
    """Return the first day of the month, defaulting to this month; 422 if it isn't real."""
    if month is None:
        return datetime.now(UTC).date().replace(day=1)
    try:
        return date.fromisoformat(f"{month}-01")
    except ValueError as exc:  # e.g. 2026-13
        raise HTTPException(422, "month must be a real month, as YYYY-MM.") from exc
