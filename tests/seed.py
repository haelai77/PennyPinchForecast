"""Helpers that put rows straight into the test database for the read-endpoint tests."""

from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import encrypt
from app.models import Account, BalanceSnapshot, Connection, Transaction


async def add_account(
    session: AsyncSession,
    bank: str = "first direct",
    name: str = "Current",
    currency: str = "GBP",
    synced_at: datetime | None = None,
    kind: str = "account",
) -> int:
    """Add a connection with one account and return the account's id."""
    connection = Connection(
        provider="truelayer",
        bank_id=f"ob-{bank.replace(' ', '-')}-{name}",
        bank_name=bank,
        access_token=encrypt("a"),
        refresh_token=None,
        access_token_expires_at=datetime(2030, 1, 1).astimezone(),
        last_synced_at=synced_at,
    )
    session.add(connection)
    await session.flush()
    account = Account(
        connection_id=connection.id,
        provider_account_id=f"acc-{name}",
        kind=kind,
        account_type="TRANSACTION",
        display_name=name,
        currency=currency,
    )
    session.add(account)
    await session.commit()
    return account.id


async def add_balance(
    session: AsyncSession, account_id: int, current: str, as_of: datetime, currency: str = "GBP"
) -> None:
    """Add a balance snapshot for the account."""
    session.add(
        BalanceSnapshot(
            account_id=account_id,
            current=Decimal(current),
            available=None,
            currency=currency,
            as_of=as_of,
        )
    )
    await session.commit()


async def add_transactions(
    session: AsyncSession,
    account_id: int,
    *items: tuple[datetime, str],
    pending: bool = False,
    category: str | None = "PURCHASE",
    currency: str = "GBP",
    description: str = "Item",
) -> list[int]:
    """Add (booked_at, amount) transactions; returns their ids in the order given."""
    rows = [
        Transaction(
            account_id=account_id,
            provider_transaction_id=f"{'p' if pending else 'b'}-{account_id}-{at.isoformat()}-{i}",
            booked_at=at,
            description=description,
            amount=Decimal(amount),
            currency=currency,
            category=category,
            classification=[],
            is_pending=pending,
            raw={},
        )
        for i, (at, amount) in enumerate(items)
    ]
    session.add_all(rows)
    await session.commit()
    return [row.id for row in rows]


def days(start: datetime, n: int) -> list[datetime]:
    """`n` consecutive days starting at `start`."""
    return [start + timedelta(days=i) for i in range(n)]
