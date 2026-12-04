"""Bank accounts under a connection, unique per (connection, provider account ID).

Functions take plain values and don't commit.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Account, Transaction


@dataclass(frozen=True)
class AccountValues:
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
