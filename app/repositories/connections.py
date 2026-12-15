"""Bank connections: one row per (provider, bank).

Functions take plain values (tokens already encrypted) and don't commit.
"""

from datetime import datetime

from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Account, Connection


async def upsert_connection(
    session: AsyncSession,
    *,
    provider: str,
    bank_id: str,
    bank_name: str | None,
    access_token: str,
    refresh_token: str | None,
    access_token_expires_at: datetime,
    consent_expires_at: datetime | None,
) -> Connection:
    """Insert the bank's connection, or replace its tokens if the bank was connected before."""
    stmt = insert(Connection).values(
        provider=provider,
        bank_id=bank_id,
        bank_name=bank_name,
        access_token=access_token,
        refresh_token=refresh_token,
        access_token_expires_at=access_token_expires_at,
        consent_expires_at=consent_expires_at,
    )
    stmt = stmt.on_conflict_do_update(
        index_elements=[Connection.provider, Connection.bank_id],
        set_={
            "bank_name": stmt.excluded.bank_name,
            "access_token": stmt.excluded.access_token,
            # Keep the stored refresh token if the new exchange didn't return one.
            "refresh_token": func.coalesce(stmt.excluded.refresh_token, Connection.refresh_token),
            "access_token_expires_at": stmt.excluded.access_token_expires_at,
            "consent_expires_at": stmt.excluded.consent_expires_at,
            "updated_at": func.now(),
        },
    ).returning(Connection)
    connection = await session.scalar(stmt, execution_options={"populate_existing": True})
    assert connection is not None  # RETURNING always yields the inserted or updated row
    return connection


async def get_connection_for_update(session: AsyncSession, connection_id: int) -> Connection | None:
    """Load a connection and lock its row until the transaction ends.

    Uses FOR NO KEY UPDATE: it blocks other writers to this row but not inserts of rows that
    reference it (accounts, transactions), so a sync in progress can't deadlock a refresh.
    """
    return await session.scalar(
        select(Connection)
        .where(Connection.id == connection_id)
        .with_for_update(key_share=True)
        .execution_options(populate_existing=True)
    )


async def list_connections(session: AsyncSession, provider: str) -> list[Connection]:
    """Every connection through `provider`, oldest first."""
    query = select(Connection).where(Connection.provider == provider).order_by(Connection.id)
    return list((await session.scalars(query)).all())


async def get_or_create_tokenless_connection(
    session: AsyncSession, provider: str, bank_id: str, bank_name: str
) -> int:
    """The id of a connection that needs no bank tokens (e.g. Trading 212)."""
    stmt = insert(Connection).values(provider=provider, bank_id=bank_id, bank_name=bank_name)
    stmt = stmt.on_conflict_do_update(
        index_elements=[Connection.provider, Connection.bank_id],
        set_={"bank_name": stmt.excluded.bank_name},
    ).returning(Connection.id)
    return (await session.execute(stmt)).scalar_one()


async def mark_synced(session: AsyncSession, connection_id: int, synced_at: datetime) -> None:
    """Record when the connection last synced successfully."""
    await session.execute(
        update(Connection)
        .where(Connection.id == connection_id)
        .values(last_synced_at=synced_at, updated_at=func.now())
    )


async def mark_changed(session: AsyncSession, account_id: int) -> None:
    """Record that an account's data changed outside a sync (a portfolio rebuild), so the cached
    forecast, versioned by latest_change, is computed afresh."""
    owner = select(Account.connection_id).where(Account.id == account_id).scalar_subquery()
    await session.execute(
        update(Connection).where(Connection.id == owner).values(updated_at=func.now())
    )


async def last_sync(session: AsyncSession) -> datetime | None:
    """When any connection last synced successfully, or None before the first sync."""
    return await session.scalar(select(func.max(Connection.last_synced_at)))


async def latest_change(session: AsyncSession) -> datetime | None:
    """When any connection last changed. Every sync that writes data updates its connection in
    the same transaction, so this works as a version number for everything synced."""
    return await session.scalar(select(func.max(Connection.updated_at)))
