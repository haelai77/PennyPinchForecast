"""What each account held a day, a week, a month and a year before the newest sync, to show
changes.

Every account is measured from the same moment, so a transfer between two of them counts on both
sides or on neither.

A bank account is worked out backwards: its balance now, less everything booked since. That is
right even if nothing synced back then, as long as its transactions reach that far. An investment
also moves with share prices, so it uses the value recorded nearest the time, plus the money paid
in or out between the two.
"""

from datetime import UTC, datetime, time, timedelta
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


async def past_balances(
    session: AsyncSession, row: AccountWithBalance, newest_sync: datetime | None
) -> PastBalances:
    """The account's balance at the start of each period before `newest_sync`, the last time any
    account synced; None where it isn't known."""
    if row.balance is None or newest_sync is None:
        return PastBalances()
    moments = {name: newest_sync - length for name, length in PERIODS.items()}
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
    """An investment's value at a moment, from the last synced value or else the last rebuilt."""
    synced = await balances_repo.balance_at(session, account_id, at, REACH)
    if synced is not None:
        value, known_at = synced.current, synced.as_of
    else:
        rebuilt = await portfolio_repo.list_values(
            session, account_id, at.date() - REACH, at.date()
        )
        if not rebuilt:
            return None
        value = rebuilt[-1].value
        known_at = datetime.combine(rebuilt[-1].day + timedelta(days=1), time(), UTC)  # day's end
    _, [since_known, since_at] = await transactions_repo.booked_since(
        session, account_id, [known_at, at]
    )
    return value + since_known - since_at
