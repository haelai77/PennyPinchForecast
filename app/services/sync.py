"""Syncing a bank: copy its accounts, balances and transactions from TrueLayer into Postgres.

Each connection syncs in two phases:
1. Fetch everything from TrueLayer, with no database transaction open.
2. Write it all in one transaction and commit once. A failure part-way leaves nothing behind.

The first sync, run straight after the user approves access at their bank, asks for full history:
banks only allow more than 90 days within five minutes of that approval.

If the last successful sync is too old for the 89-day window to reach, the sync refuses with
ReconnectRequired instead of leaving a silent hole: reconnecting reopens the five-minute window
and its first sync imports full history again.

Running a sync twice gives the same rows: accounts and booked transactions are upserted by
TrueLayer's IDs, balances are unique per timestamp, and pending transactions are replaced.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from http import HTTPStatus

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.integrations.truelayer import (
    TrueLayerAccount,
    TrueLayerAuthClient,
    TrueLayerBalance,
    TrueLayerDataClient,
    TrueLayerError,
    TrueLayerProvider,
    TrueLayerRejected,
    TrueLayerTransaction,
    TrueLayerUnavailable,
)
from app.models import Account, AccountKind, Connection, Provider
from app.repositories import accounts as accounts_repo
from app.repositories import balance_snapshots as balances_repo
from app.repositories import connections as connections_repo
from app.repositories import transactions as transactions_repo
from app.services.tokens import ReconnectRequired, get_valid_access_token

# Without a fresh bank approval, banks allow only the last 90 days: stay just inside that.
MAX_HISTORY = timedelta(days=89)
# Within five minutes of the approval, ask for this much; banks return what they keep.
FULL_HISTORY = timedelta(days=6 * 365)
# Re-read this far before the newest booked transaction: banks sometimes book items late.
OVERLAP = timedelta(days=7)
# The Data API answers these when the token or consent is no longer valid.
RECONNECT_STATUSES = {HTTPStatus.UNAUTHORIZED, HTTPStatus.FORBIDDEN}
# The bank wants a fresh login for this resource (Chase's account list after a few minutes).
SCA_EXCEEDED = "sca_exceeded"


class SyncStatus(StrEnum):
    """How a connection's sync ended."""

    SYNCED = "synced"
    RECONNECT_REQUIRED = "reconnect_required"  # the user must reconnect this bank
    UNAVAILABLE = "unavailable"  # TrueLayer or the bank is down; retry later
    LIMIT_REACHED = "limit_reached"  # the bank refuses more reads for now; retry later
    FAILED = "failed"  # TrueLayer answered with something unexpected


@dataclass(frozen=True)
class SyncResult:
    """What one connection's sync did, or why it failed."""

    connection_id: int
    bank: str
    status: SyncStatus
    accounts: int = 0
    transactions: int = 0  # booked rows written (new or updated)
    pending: int = 0
    balances: int = 0  # new snapshots
    message: str | None = None


@dataclass
class _FetchedAccount:
    """Everything TrueLayer returned for one account, before anything is written."""

    account: TrueLayerAccount
    balance: TrueLayerBalance
    booked: list[TrueLayerTransaction] = field(default_factory=list)
    pending: list[TrueLayerTransaction] = field(default_factory=list)


async def sync_all(
    session: AsyncSession,
    auth: TrueLayerAuthClient,
    http: httpx.AsyncClient,
    *,
    user_ip: str | None = None,
    sessionmaker: async_sessionmaker[AsyncSession] | None = None,
    now: datetime | None = None,
) -> list[SyncResult]:
    """Sync every connected bank. One bank failing doesn't stop the others.

    `user_ip` is the user's address when they asked for this sync; None for a background sync.
    """
    # Only open-banking connections: Trading 212 has its own sync (services/trading212.py).
    connections = await connections_repo.list_connections(session, Provider.TRUELAYER)
    ids = [(c.id, c.bank_name or c.bank_id) for c in connections]
    await session.commit()  # end the read transaction before calling TrueLayer

    return [
        await try_sync_connection(
            session,
            connection_id,
            bank,
            auth,
            http,
            user_ip=user_ip,
            sessionmaker=sessionmaker,
            now=now,
        )
        for connection_id, bank in ids
    ]


async def try_sync_connection(
    session: AsyncSession,
    connection_id: int,
    bank: str,
    auth: TrueLayerAuthClient,
    http: httpx.AsyncClient,
    *,
    full_history: bool = False,
    user_ip: str | None = None,
    sessionmaker: async_sessionmaker[AsyncSession] | None = None,
    now: datetime | None = None,
) -> SyncResult:
    """Like sync_connection, but a TrueLayer failure becomes a result instead of an exception."""
    try:
        return await sync_connection(
            session,
            connection_id,
            auth,
            http,
            full_history=full_history,
            user_ip=user_ip,
            sessionmaker=sessionmaker,
            now=now,
        )
    except ReconnectRequired as exc:
        status: SyncStatus = SyncStatus.RECONNECT_REQUIRED
        error: Exception = exc
    except TrueLayerUnavailable as exc:
        status, error = SyncStatus.UNAVAILABLE, exc
    except TrueLayerError as exc:
        limited = (
            isinstance(exc, TrueLayerRejected) and exc.status_code == HTTPStatus.TOO_MANY_REQUESTS
        )
        status, error = SyncStatus.LIMIT_REACHED if limited else SyncStatus.FAILED, exc
    await session.rollback()  # nothing from this bank is written
    return SyncResult(connection_id, bank, status, message=str(error))


async def sync_connection(
    session: AsyncSession,
    connection_id: int,
    auth: TrueLayerAuthClient,
    http: httpx.AsyncClient,
    *,
    full_history: bool = False,
    user_ip: str | None = None,
    sessionmaker: async_sessionmaker[AsyncSession] | None = None,
    now: datetime | None = None,
) -> SyncResult:
    """Sync one bank and commit. Raises ReconnectRequired or a TrueLayerError on failure.

    `full_history` asks for FULL_HISTORY; only use it within five minutes of the bank approval.
    `sessionmaker` and `now` are for tests; the token refresh uses them too.
    """
    now = now or datetime.now(UTC)
    connection = await session.get(Connection, connection_id, populate_existing=True)
    if connection is None:
        raise ReconnectRequired("The connection no longer exists.")
    bank = connection.bank_name or connection.bank_id
    if not full_history:
        _require_no_gap(bank, connection.last_synced_at or connection.created_at, now)
    newest = await accounts_repo.latest_booked_at(session, connection_id)
    known = [
        _as_truelayer_account(a, connection)
        for a in await accounts_repo.known_accounts(session, connection_id)
    ]
    await session.commit()  # no transaction stays open during the network calls below

    # Before any write to the connection row: a refresh needs that row's lock.
    token = await get_valid_access_token(connection, auth, sessionmaker=sessionmaker, now=now)
    try:
        since = now - FULL_HISTORY if full_history else None
        fetched = await _fetch(TrueLayerDataClient(http, token, user_ip), newest, now, since, known)
    except TrueLayerRejected as exc:
        if exc.status_code in RECONNECT_STATUSES:
            raise ReconnectRequired(f"TrueLayer no longer gives access to {bank}.") from exc
        raise

    result = await _write(session, connection_id, bank, fetched, now)
    await session.commit()
    return result


async def _fetch(
    data: TrueLayerDataClient,
    newest: dict[str, datetime],
    now: datetime,
    full_history_since: datetime | None,
    known: list[TrueLayerAccount],
) -> list[_FetchedAccount]:
    """Everything TrueLayer has for each account, before anything is written."""
    try:
        accounts = await data.accounts()
    except TrueLayerRejected as exc:
        # Chase only lists accounts (they include account numbers) shortly after a login, but
        # keeps serving balances and transactions: carry on with the accounts already known.
        if exc.error != SCA_EXCEEDED or not known:
            raise
        accounts = known
    fetched = []
    for account in accounts:
        since = full_history_since or _history_start(newest.get(account.account_id), now)
        fetched.append(
            _FetchedAccount(
                account=account,
                balance=await data.balance(account.account_id),
                booked=await data.transactions(account.account_id, since, now),
                pending=await data.pending_transactions(account.account_id),
            )
        )
    return fetched


def _as_truelayer_account(account: Account, connection: Connection) -> TrueLayerAccount:
    """A stored account in the shape TrueLayer's account list returns."""
    return TrueLayerAccount(
        account_id=account.provider_account_id,
        account_type=account.account_type,
        display_name=account.display_name,
        currency=account.currency,
        provider=TrueLayerProvider(
            provider_id=connection.bank_id, display_name=account.provider_name
        ),
    )


def _require_no_gap(bank: str, covered_until: datetime, now: datetime) -> None:
    """Refuse to sync if transactions between the last sync and the window would be missed.

    Based on the last successful sync (or when the bank was connected), not the newest
    transaction: an account with no recent activity has no gap. OVERLAP is kept as margin
    for late bookings dated before the last sync.
    """
    if covered_until < now - (MAX_HISTORY - OVERLAP):
        raise ReconnectRequired(
            f"{bank} last synced on {covered_until:%d %b %Y}, too long ago for the bank to share "
            "everything since. Reconnect it to import the missing transactions."
        )


def _history_start(newest_booked: datetime | None, now: datetime) -> datetime:
    """Fetch from a week before the newest booked transaction, but no further back than allowed."""
    earliest = now - MAX_HISTORY
    if newest_booked is None:
        return earliest
    return max(newest_booked - OVERLAP, earliest)


async def _write(
    session: AsyncSession,
    connection_id: int,
    bank: str,
    fetched: Sequence[_FetchedAccount],
    now: datetime,
) -> SyncResult:
    """Store the fetched accounts, balances and transactions and mark the connection synced."""
    # Lock the connection: two syncs of the same bank run one after the other, not interleaved.
    if await connections_repo.get_connection_for_update(session, connection_id) is None:
        raise ReconnectRequired("The connection was deleted during the sync.")

    account_ids = await accounts_repo.upsert_accounts(
        session, connection_id, [_account_values(f.account) for f in fetched]
    )
    booked = pending = balances = 0
    for f in fetched:
        account_id = account_ids[f.account.account_id]
        balances += await balances_repo.add_balance_snapshot(
            session, account_id, _balance_values(f.balance)
        )
        booked += await transactions_repo.upsert_booked(
            session, account_id, [_transaction_values(t) for t in f.booked]
        )
        pending += await transactions_repo.replace_pending(
            session, account_id, [_transaction_values(t) for t in f.pending]
        )
    await connections_repo.mark_synced(session, connection_id, now)
    return SyncResult(
        connection_id,
        bank,
        SyncStatus.SYNCED,
        accounts=len(account_ids),
        transactions=booked,
        pending=pending,
        balances=balances,
    )


def _account_values(account: TrueLayerAccount) -> accounts_repo.AccountValues:
    """Map a TrueLayer account to the values stored for it."""
    return accounts_repo.AccountValues(
        provider_account_id=account.account_id,
        kind=AccountKind.ACCOUNT,
        account_type=account.account_type,
        display_name=account.display_name,
        currency=account.currency,
        provider_name=account.provider.display_name if account.provider else None,
    )


def _balance_values(balance: TrueLayerBalance) -> balances_repo.BalanceValues:
    """Map a TrueLayer balance to the values stored for it."""
    return balances_repo.BalanceValues(
        current=balance.current,
        available=balance.available,
        currency=balance.currency,
        as_of=balance.update_timestamp,
    )


def _transaction_values(t: TrueLayerTransaction) -> transactions_repo.TransactionValues:
    """Map a TrueLayer transaction to the values stored for it."""
    return transactions_repo.TransactionValues(
        provider_transaction_id=t.transaction_id,
        booked_at=t.timestamp,
        description=t.description,
        amount=t.amount,
        currency=t.currency,
        transaction_type=t.transaction_type,
        category=t.transaction_category,
        classification=t.transaction_classification,
        merchant_name=t.merchant_name,
        raw=t.raw,
    )
