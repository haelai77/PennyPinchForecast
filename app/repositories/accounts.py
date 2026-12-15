"""Bank accounts under a connection, unique per (connection, provider account ID).

Functions take plain values and don't commit.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.models import Account, BalanceSnapshot, Connection, Transaction


@dataclass(frozen=True)
class AccountValues:
    """The fields needed to insert or update one account."""

    provider_account_id: str
    kind: str  # an AccountKind value
    account_type: str | None
    display_name: str
    currency: str
    provider_name: str | None


async def upsert_accounts(
    session: AsyncSession, connection_id: int, accounts: Sequence[AccountValues]
) -> dict[str, int]:
    """Insert new accounts and update known ones. Returns {provider account ID: account ID}."""
    if not accounts:
        return {}
    stmt = insert(Account).values(
        [{"connection_id": connection_id, **vars(account)} for account in accounts]
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=[Account.connection_id, Account.provider_account_id],
        set_={
            "kind": stmt.excluded.kind,
            "account_type": stmt.excluded.account_type,
            "display_name": stmt.excluded.display_name,
            "currency": stmt.excluded.currency,
            "provider_name": stmt.excluded.provider_name,
            "updated_at": func.now(),
        },
    ).returning(Account.provider_account_id, Account.id)
    rows = await session.execute(stmt)
    return {provider_account_id: account_id for provider_account_id, account_id in rows}


async def latest_booked_at(session: AsyncSession, connection_id: int) -> dict[str, datetime]:
    """The newest booked transaction time per account: {provider account ID: booked_at}."""
    rows = await session.execute(
        select(Account.provider_account_id, func.max(Transaction.booked_at))
        .join(Transaction, Transaction.account_id == Account.id)
        .where(Account.connection_id == connection_id, Transaction.is_pending.is_(False))
        .group_by(Account.provider_account_id)
    )
    return {provider_account_id: booked_at for provider_account_id, booked_at in rows}


@dataclass(frozen=True)
class AccountWithBalance:
    """An account with its bank, last sync time and newest balance."""

    account: Account
    bank: str
    last_synced_at: datetime | None
    balance: BalanceSnapshot | None  # newest snapshot, if any


async def list_accounts(session: AsyncSession) -> list[AccountWithBalance]:
    """Every account with its bank and newest balance, ordered by bank then name, ignoring case
    (so the order is the same whatever the database's collation: Neon's puts capitals first)."""
    newest = (
        select(BalanceSnapshot)
        .ext(distinct_on(BalanceSnapshot.account_id))  # Postgres: first row per account
        .order_by(BalanceSnapshot.account_id, BalanceSnapshot.as_of.desc())
        .subquery()
    )
    latest = aliased(BalanceSnapshot, newest)
    bank = func.coalesce(Connection.bank_name, Connection.bank_id)
    rows = await session.execute(
        select(Account, bank, Connection.last_synced_at, latest)
        .join(Connection, Account.connection_id == Connection.id)
        .outerjoin(latest, latest.account_id == Account.id)
        .order_by(func.lower(bank), func.lower(Account.display_name), Account.id)
    )
    return [AccountWithBalance(*row) for row in rows]


async def account_exists(session: AsyncSession, account_id: int) -> bool:
    """Whether an account with this id exists."""
    return await session.get(Account, account_id) is not None


async def find_account(session: AsyncSession, provider: str) -> int | None:
    """The id of the first account under a provider (e.g. the one Trading 212 account)."""
    return await session.scalar(
        select(Account.id)
        .join(Connection, Account.connection_id == Connection.id)
        .where(Connection.provider == provider)
        .order_by(Account.id)
        .limit(1)
    )


async def known_accounts(session: AsyncSession, connection_id: int) -> list[Account]:
    """The accounts already stored for a connection."""
    query = select(Account).where(Account.connection_id == connection_id).order_by(Account.id)
    return list((await session.scalars(query)).all())
