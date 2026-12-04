"""Transactions: booked rows are upserted by provider ID; pending rows are replaced every sync.

Pending transactions may get a new ID when they are booked, so keeping old pending rows would
count the same spending twice. Functions take plain values and don't commit.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import delete, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Transaction


@dataclass(frozen=True)
class TransactionValues:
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
