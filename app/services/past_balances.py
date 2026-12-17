"""What each account held a day, a week, a month and a year before its last sync, to show changes.

A bank account is worked out backwards: its balance now, less everything booked since. That is
right even if nothing synced back then, as long as its transactions reach that far. An investment
also moves with share prices, so it uses the value recorded at the time.
"""

from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AccountKind
from app.repositories import balance_snapshots as balances_repo
from app.repositories import portfolio_values as portfolio_repo
from app.repositories import transactions as transactions_repo
from app.repositories.accounts import AccountWithBalance
from app.schemas.accounts import PastBalances

PERIODS = {
    "day": timedelta(days=1),
    "week": timedelta(days=7),
    "month": timedelta(days=30),
    "year": timedelta(days=365),
}
REACH = timedelta(days=1)  # how much older than the moment asked for a value may be


async def past_balances(session: AsyncSession, row: AccountWithBalance) -> PastBalances:
    """The account's balance at the start of each period; None where it isn't known."""
    if row.balance is None or row.last_synced_at is None:
        return PastBalances()
    moments = {name: row.last_synced_at - length for name, length in PERIODS.items()}
    if row.account.kind == AccountKind.INVESTMENT:
        return PastBalances(
            **{name: await _value_at(session, row.account.id, at) for name, at in moments.items()}
        )
    first, moved = await transactions_repo.booked_since(
        session, row.account.id, list(moments.values())
    )
    past = {name: row.balance.current - m for name, m in zip(moments, moved, strict=True)}
    # Before the first transaction the account was either not open yet (it works back to nothing)
    # or the bank's history stops short, and then the balance isn't known.
    return PastBalances(
        **{
            name: balance
            for name, balance in past.items()
            if balance == 0 or (first is not None and first <= moments[name])
        }
    )


async def _value_at(session: AsyncSession, account_id: int, at: datetime) -> Decimal | None:
    """An investment's value at a moment: the last synced, or the last rebuilt."""
    synced = await balances_repo.balance_at(session, account_id, at, REACH)
    if synced is not None:
        return synced
    day = at.date()
    rebuilt = await portfolio_repo.list_values(session, account_id, day - REACH, day)
    return rebuilt[-1].value if rebuilt else None
