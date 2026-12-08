"""Daily portfolio values: replaced as a whole by each rebuild. Doesn't commit."""

from collections.abc import Sequence
from datetime import date

from sqlalchemy import delete, insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import PortfolioValue
from app.portfolio.valuation import DailyValue


async def replace_values(
    session: AsyncSession, account_id: int, values: Sequence[DailyValue]
) -> None:
    """Swap the account's stored history for `values`."""
    await session.execute(delete(PortfolioValue).where(PortfolioValue.account_id == account_id))
    if values:
        rows = [
            {"account_id": account_id, "day": v.day, "value": v.value, "cash": v.cash}
            for v in values
        ]
        await session.execute(insert(PortfolioValue), rows)


async def list_values(
    session: AsyncSession, account_id: int, since: date | None, until: date | None
) -> list[PortfolioValue]:
    """The account's daily values, oldest first, between two days (both inclusive)."""
    query = select(PortfolioValue).where(PortfolioValue.account_id == account_id)
    if since:
        query = query.where(PortfolioValue.day >= since)
    if until:
        query = query.where(PortfolioValue.day <= until)
    return list((await session.scalars(query.order_by(PortfolioValue.day))).all())
