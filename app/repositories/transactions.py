"""Transactions: booked rows are upserted by provider ID; pending rows are replaced every sync.

Pending transactions may get a new ID when they are booked, so keeping old pending rows would
count the same spending twice. Functions take plain values and don't commit.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import Row, delete, func, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Transaction

# Buying or selling shares moves cash into or out of shares inside the same account: it isn't
# income or spending, so money totals and the forecast leave these rows out.
TRADE = "TRADE"
_NOT_A_TRADE = Transaction.category.is_distinct_from(TRADE)


@dataclass(frozen=True)
class TransactionValues:
    """The fields needed to insert or update one transaction."""

    provider_transaction_id: str
    booked_at: datetime
    description: str
    amount: Decimal  # negative is money out
    currency: str
    transaction_type: str | None
    category: str | None
    classification: list[str]
    merchant_name: str | None
    raw: dict[str, Any] = field(default_factory=dict)


def _rows(account_id: int, transactions: Sequence[TransactionValues], *, pending: bool) -> list:
    """Turn transactions into insert rows for one account, flagged pending or booked."""
    return [{"account_id": account_id, "is_pending": pending, **vars(t)} for t in transactions]


async def upsert_booked(
    session: AsyncSession, account_id: int, transactions: Sequence[TransactionValues]
) -> int:
    """Insert new booked transactions and update known ones. Returns how many were written."""
    if not transactions:
        return 0
    stmt = insert(Transaction).values(_rows(account_id, transactions, pending=False))
    stmt = stmt.on_conflict_do_update(
        index_elements=[Transaction.account_id, Transaction.provider_transaction_id],
        set_={
            column: stmt.excluded[column]
            for column in (
                "booked_at",
                "description",
                "amount",
                "currency",
                "transaction_type",
                "category",
                "classification",
                "merchant_name",
                "is_pending",
                "raw",
            )
        }
        | {"updated_at": func.now()},
    )
    await session.execute(stmt)
    return len(transactions)


async def replace_pending(
    session: AsyncSession, account_id: int, transactions: Sequence[TransactionValues]
) -> int:
    """Delete the account's pending rows and insert the current ones. Returns how many were added.

    Call after `upsert_booked`: a pending item whose ID is already booked is skipped.
    """
    await session.execute(
        delete(Transaction).where(
            Transaction.account_id == account_id, Transaction.is_pending.is_(True)
        )
    )
    if not transactions:
        return 0
    stmt = (
        insert(Transaction)
        .values(_rows(account_id, transactions, pending=True))
        .on_conflict_do_nothing(
            index_elements=[Transaction.account_id, Transaction.provider_transaction_id]
        )
        .returning(Transaction.id)
    )
    return len((await session.scalars(stmt)).all())


@dataclass(frozen=True)
class TransactionFilter:
    """Which transactions to list or count. `since` is inclusive, `until` exclusive."""

    account_id: int | None = None
    since: datetime | None = None
    until: datetime | None = None
    include_pending: bool = True

    def conditions(self) -> list[Any]:
        """The WHERE clauses for this filter."""
        where = []
        if self.account_id is not None:
            where.append(Transaction.account_id == self.account_id)
        if self.since is not None:
            where.append(Transaction.booked_at >= self.since)
        if self.until is not None:
            where.append(Transaction.booked_at < self.until)
        if not self.include_pending:
            where.append(Transaction.is_pending.is_(False))
        return where


async def list_transactions(
    session: AsyncSession,
    *,
    limit: int,
    where: TransactionFilter = TransactionFilter(),
    before: tuple[datetime, int] | None = None,
    offset: int = 0,
) -> list[Transaction]:
    """Newest first.

    Two ways to page. Keyset: pass the last row's (booked_at, id) as `before`; pages stay correct
    while new transactions arrive. Offset: skip `offset` rows, for jumping straight to page N.
    """
    query = select(Transaction).where(*where.conditions())
    if before is not None:
        query = query.where(tuple_(Transaction.booked_at, Transaction.id) < tuple_(*before))
    query = query.order_by(Transaction.booked_at.desc(), Transaction.id.desc())
    return list((await session.scalars(query.offset(offset).limit(limit))).all())


async def count_transactions(session: AsyncSession, where: TransactionFilter) -> int:
    """How many transactions match the filter."""
    query = select(func.count()).select_from(Transaction).where(*where.conditions())
    return await session.scalar(query) or 0


async def month_totals(session: AsyncSession, since: datetime, until: datetime) -> list[Row]:
    """Per currency: (currency, money_in, money_out), booked and pending, in [since, until)."""
    money_in = func.coalesce(func.sum(Transaction.amount).filter(Transaction.amount > 0), 0)
    money_out = func.coalesce(func.sum(Transaction.amount).filter(Transaction.amount < 0), 0)
    rows = await session.execute(
        select(Transaction.currency, money_in, money_out)
        .where(Transaction.booked_at >= since, Transaction.booked_at < until, _NOT_A_TRADE)
        .group_by(Transaction.currency)
    )
    return list(rows)


async def spending_by_category(
    session: AsyncSession, since: datetime, until: datetime
) -> list[Row]:
    """Per currency and category: (currency, category, total, count) of money out, biggest first."""
    total = func.sum(Transaction.amount)
    category = func.coalesce(Transaction.category, "UNCATEGORISED")
    rows = await session.execute(
        select(Transaction.currency, category, total, func.count())
        .where(
            Transaction.booked_at >= since,
            Transaction.booked_at < until,
            Transaction.amount < 0,
            _NOT_A_TRADE,
        )
        .group_by(Transaction.currency, category)
        .order_by(Transaction.currency, total)  # most negative = biggest spend first
    )
    return list(rows)


async def booked_for_accounts(session: AsyncSession, account_ids: Collection[int]) -> list[Row]:
    """Booked transactions of these accounts: (account_id, booked_at, amount, description,
    category). The forecast's input."""
    rows = await session.execute(
        select(
            Transaction.account_id,
            Transaction.booked_at,
            Transaction.amount,
            Transaction.description,
            Transaction.category,
        ).where(
            Transaction.is_pending.is_(False),
            Transaction.account_id.in_(account_ids),
            _NOT_A_TRADE,
        )
    )
    return list(rows)


async def booked_since(
    session: AsyncSession, account_id: int, moments: Sequence[datetime]
) -> tuple[datetime | None, list[Decimal]]:
    """When the account's first transaction was booked, and the net money booked after each of these
    moments, in the same order. Trades are left out: they don't change what an account is worth."""
    sums = [
        func.coalesce(func.sum(Transaction.amount).filter(Transaction.booked_at > at), 0)
        for at in moments
    ]
    rows = await session.execute(
        select(func.min(Transaction.booked_at), *sums).where(
            Transaction.account_id == account_id,
            Transaction.is_pending.is_(False),
            _NOT_A_TRADE,
        )
    )
    first, *moved = rows.one()
    return first, moved
