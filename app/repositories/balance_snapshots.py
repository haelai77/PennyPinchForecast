"""Balance snapshots: one row per (account, as_of). Takes plain values and doesn't commit."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import BalanceSnapshot


@dataclass(frozen=True)
class BalanceValues:
    """The fields needed to store one balance snapshot."""

    current: Decimal
    available: Decimal | None
    currency: str
    as_of: datetime


async def add_balance_snapshot(
    session: AsyncSession, account_id: int, balance: BalanceValues
) -> bool:
    """Record a balance unless one with the same as_of exists. Returns True if a row was added."""
    stmt = (
        insert(BalanceSnapshot)
        .values(account_id=account_id, **vars(balance))
        .on_conflict_do_nothing(index_elements=[BalanceSnapshot.account_id, BalanceSnapshot.as_of])
        .returning(BalanceSnapshot.id)
    )
    return await session.scalar(stmt) is not None


async def balance_at(
    session: AsyncSession, account_id: int, at: datetime, reach: timedelta
) -> Decimal | None:
    """The newest balance recorded by `at`, unless it was more than `reach` old by then."""
    return await session.scalar(
        select(BalanceSnapshot.current)
        .where(
            BalanceSnapshot.account_id == account_id,
            BalanceSnapshot.as_of <= at,
            BalanceSnapshot.as_of >= at - reach,
        )
        .order_by(BalanceSnapshot.as_of.desc())
        .limit(1)
    )
