"""Syncing copies TrueLayer data into Postgres once: repeat syncs and booked pending items don't
double count, and a failing bank writes nothing and doesn't stop the others.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any

import httpx
import pytest
import respx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.crypto import encrypt
from app.integrations.truelayer.auth import TOKEN_URL
from app.integrations.truelayer.data import ACCOUNTS_URL, ME_URL
from app.models import Account, BalanceSnapshot, Connection, ForecastCache, Transaction
from app.services.connections import complete_connection
from app.services.sync import (
    FULL_HISTORY,
    MAX_HISTORY,
    OVERLAP,
    SyncStatus,
    sync_all,
    sync_connection,
)
from app.services.tokens import ReconnectRequired

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def tx(tx_id: str, amount: str, day: int = 20, **extra: Any) -> dict[str, Any]:
    """A TrueLayer transaction item dated in November 2026."""
    return {
        "transaction_id": tx_id,
        "timestamp": f"2026-11-{day:02d}T09:00:00+00:00",
        "description": f"Item {tx_id}",
        "amount": float(amount),
        "currency": "GBP",
        "transaction_type": "DEBIT" if amount.startswith("-") else "CREDIT",
        "transaction_category": "PURCHASE",
        "transaction_classification": ["Shopping"],
        "merchant_name": "Shop",
        **extra,
    }


def results(*items: dict[str, Any]) -> httpx.Response:
    """A TrueLayer response wrapping the items in `results`."""
    return httpx.Response(200, json={"results": list(items)})


def mock_bank(
    account_id: str = "acc-1",
    *,
    token: str = "access-1",
    booked: list[dict[str, Any]] | None = None,
    pending: list[dict[str, Any]] | httpx.Response | None = None,
    balance_at: str = "2026-12-01T11:00:00+00:00",
) -> dict[str, respx.Route]:
    """Fake TrueLayer's Data API for one account, answering only requests with `token`."""
    auth = {"Authorization": f"Bearer {token}"}
    base = f"{ACCOUNTS_URL}/{account_id}"
    account = {
        "account_id": account_id,
        "account_type": "TRANSACTION",
        "display_name": "Current account",
        "currency": "GBP",
        "provider": {"provider_id": "ob-first-direct", "display_name": "first direct"},
    }
    balance = {
        "currency": "GBP",
        "current": 1234.56,
        "available": 1200,
        "update_timestamp": balance_at,
    }
    pending_response = pending if isinstance(pending, httpx.Response) else results(*(pending or []))
    return {
        "accounts": respx.get(ACCOUNTS_URL, headers=auth).mock(return_value=results(account)),
        "balance": respx.get(f"{base}/balance", headers=auth).mock(return_value=results(balance)),
        "booked": respx.get(f"{base}/transactions", headers=auth).mock(
            return_value=results(*(booked or []))
        ),
        "pending": respx.get(f"{base}/transactions/pending", headers=auth).mock(
            return_value=pending_response
        ),
    }


async def make_connection(
    session_maker: async_sessionmaker[AsyncSession],
    bank_id: str = "ob-first-direct",
    token: str = "access-1",
    expires_at: datetime = NOW + timedelta(hours=1),
) -> int:
    """Store a TrueLayer connection and return its id."""
    async with session_maker() as session:
        conn = Connection(
            provider="truelayer",
            bank_id=bank_id,
            bank_name=bank_id.removeprefix("ob-"),
            access_token=encrypt(token),
            refresh_token=encrypt("refresh-1"),
            access_token_expires_at=expires_at,
        )
        session.add(conn)
        await session.commit()
        return conn.id


@pytest.fixture
def sync(session_maker, truelayer_auth, http):
    """Sync one connection at NOW, the way POST /sync would."""

    async def run(connection_id: int, now: datetime = NOW):
        """Sync the connection in its own session."""
        async with session_maker() as session:
            return await sync_connection(
                session, connection_id, truelayer_auth, http, sessionmaker=session_maker, now=now
            )

    return run


async def count(session: AsyncSession, model: type, *where: Any) -> int:
    """Count the model's rows matching the conditions."""
    return await session.scalar(select(func.count()).select_from(model).where(*where)) or 0


def requested_from(route: respx.Route) -> datetime:
    """The `from` date of the route's last request."""
    return datetime.fromisoformat(route.calls.last.request.url.params["from"])


# --- a normal sync ------------------------------------------------------------------------


@respx.mock
async def test_first_sync_stores_accounts_balance_and_transactions(sync, session_maker, session):
    routes = mock_bank(booked=[tx("b1", "-12.34"), tx("b2", "1500")], pending=[tx("p1", "-5")])
    conn_id = await make_connection(session_maker)

    result = await sync(conn_id)

    assert (result.status, result.accounts, result.transactions, result.pending) == (
        SyncStatus.SYNCED,
        1,
        2,
        1,
    )
    account = await session.scalar(select(Account))
    assert (account.provider_account_id, account.kind, account.provider_name) == (
        "acc-1",
        "account",
        "first direct",
    )
    balance = await session.scalar(select(BalanceSnapshot))
    assert (balance.current, balance.available) == (Decimal("1234.56"), Decimal("1200"))

    rows = {t.provider_transaction_id: t for t in await session.scalars(select(Transaction))}
    assert rows["b1"].amount == Decimal("-12.34")  # exact, not a float
    assert rows["b1"].category == "PURCHASE"
    assert rows["b1"].raw["transaction_id"] == "b1"  # TrueLayer's original item is kept
    assert (rows["b1"].is_pending, rows["p1"].is_pending) == (False, True)

    assert requested_from(routes["booked"]) == NOW - MAX_HISTORY  # as far back as allowed
    conn = await session.get(Connection, conn_id)
    assert conn.last_synced_at == NOW


@respx.mock
async def test_syncing_twice_does_not_duplicate_anything(sync, session_maker, session):
    mock_bank(booked=[tx("b1", "-12.34")], pending=[tx("p1", "-5")])
    conn_id = await make_connection(session_maker)

    await sync(conn_id)
    second = await sync(conn_id)

    assert second.balances == 0  # the bank's balance hadn't changed
    assert await count(session, Account) == 1
    assert await count(session, BalanceSnapshot) == 1
    assert await count(session, Transaction) == 2


@respx.mock
async def test_a_new_bank_balance_adds_a_snapshot(sync, session_maker, session):
    routes = mock_bank()
    conn_id = await make_connection(session_maker)
    await sync(conn_id)
    routes["balance"].mock(
        return_value=results(
            {"currency": "GBP", "current": 1000, "update_timestamp": "2026-12-01T11:30:00Z"}
        )
    )

    await sync(conn_id)

    assert await count(session, BalanceSnapshot) == 2


# --- pending transactions -----------------------------------------------------------------


@respx.mock
async def test_booking_a_pending_item_under_a_new_id_does_not_double_count(
    sync, session_maker, session
):
    routes = mock_bank(pending=[tx("pending-1", "-50")])
    conn_id = await make_connection(session_maker)
    await sync(conn_id)
    routes["booked"].mock(return_value=results(tx("booked-9", "-50")))
    routes["pending"].mock(return_value=results())

    await sync(conn_id)

    total = await session.scalar(select(func.sum(Transaction.amount)))
    assert total == Decimal("-50")
    assert (await session.scalars(select(Transaction.provider_transaction_id))).all() == [
        "booked-9"
    ]


@respx.mock
async def test_pending_item_with_an_already_booked_id_is_skipped(sync, session_maker, session):
    mock_bank(booked=[tx("same", "-20")], pending=[tx("same", "-20")])
    conn_id = await make_connection(session_maker)

    result = await sync(conn_id)

    assert result.pending == 0
    row = await session.scalar(select(Transaction))
    assert row.is_pending is False


@respx.mock
async def test_bank_without_pending_support_still_syncs(sync, session_maker, session):
    mock_bank(booked=[tx("b1", "-1")], pending=httpx.Response(501))
    conn_id = await make_connection(session_maker)

    result = await sync(conn_id)

    assert (result.status, result.transactions, result.pending) == (SyncStatus.SYNCED, 1, 0)


@respx.mock
async def test_connecting_a_bank_imports_its_full_history(session, truelayer_auth, http):
    """Banks share more than 90 days only just after approval, so the first sync runs then."""
    respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "access_token": "access-1",
                "refresh_token": "refresh-1",
                "expires_in": 3600,
                "token_type": "Bearer",
            },
        )
    )
    respx.get(ME_URL).mock(return_value=results({"provider": {"provider_id": "ob-first-direct"}}))
    routes = mock_bank(booked=[tx("b1", "-1")])
    before = datetime.now(UTC)

    connected = await complete_connection(session, "auth-code", truelayer_auth, http)

    assert (connected.first_sync.status, connected.first_sync.transactions) == (
        SyncStatus.SYNCED,
        1,
    )
    asked_from = requested_from(routes["booked"])
    assert before - FULL_HISTORY <= asked_from <= datetime.now(UTC) - FULL_HISTORY


# --- how far back to ask --------------------------------------------------------------------


NEWEST_BOOKED = datetime(2026, 11, 20, 9, tzinfo=UTC)


@respx.mock
async def test_next_sync_asks_from_a_week_before_the_newest_booked_item(sync, session_maker):
    routes = mock_bank(booked=[tx("b1", "-1", day=20)])
    conn_id = await make_connection(session_maker, expires_at=NOW + timedelta(days=365))
    await sync(conn_id)

    await sync(conn_id, now=NOW + timedelta(days=3))

    assert requested_from(routes["booked"]) == NEWEST_BOOKED - OVERLAP


@respx.mock
async def test_quiet_account_never_asks_beyond_max_history(sync, session_maker):
    """No new transactions for months is not a gap: regular syncs covered that time."""
    routes = mock_bank(booked=[tx("b1", "-1", day=20)])
    conn_id = await make_connection(session_maker, expires_at=NOW + timedelta(days=365))
    for days in (0, 50, 100):
        result = await sync(conn_id, now=NOW + timedelta(days=days))

    assert result.status == SyncStatus.SYNCED
    assert requested_from(routes["booked"]) == NOW + timedelta(days=100) - MAX_HISTORY


@respx.mock
async def test_sync_after_a_long_gap_requires_reconnecting(sync, session_maker, session):
    """The bank can't share the missing months without a fresh approval, so don't guess."""
    routes = mock_bank(booked=[tx("b1", "-1", day=20)])
    conn_id = await make_connection(session_maker, expires_at=NOW + timedelta(days=365))
    await sync(conn_id)

    with pytest.raises(ReconnectRequired, match="Reconnect"):
        await sync(conn_id, now=NOW + MAX_HISTORY - OVERLAP + timedelta(days=1))

    assert routes["booked"].call_count == 1  # nothing fetched for the refused sync


@respx.mock
async def test_reconnecting_imports_full_history_and_clears_the_gap(
    sync, session_maker, truelayer_auth, http
):
    routes = mock_bank(booked=[tx("b1", "-1", day=20)])
    conn_id = await make_connection(session_maker, expires_at=NOW + timedelta(days=365))
    await sync(conn_id)
    later = NOW + timedelta(days=200)

    async with session_maker() as s:  # what the callback runs after a reconnect
        await sync_connection(
            s,
            conn_id,
            truelayer_auth,
            http,
            full_history=True,
            sessionmaker=session_maker,
            now=later,
        )
    assert requested_from(routes["booked"]) == later - FULL_HISTORY

    assert (await sync(conn_id, now=later + timedelta(days=1))).status == SyncStatus.SYNCED


@respx.mock
async def test_a_bank_that_stops_listing_accounts_still_syncs_known_ones(sync, session_maker):
    """Chase lists accounts only shortly after a login, but keeps serving their transactions."""
    routes = mock_bank(booked=[tx("b1", "-1")])
    conn_id = await make_connection(session_maker, expires_at=NOW + timedelta(days=365))
    await sync(conn_id)
    routes["accounts"].mock(return_value=httpx.Response(403, json={"error": "sca_exceeded"}))
    routes["booked"].mock(return_value=results(tx("b1", "-1"), tx("b2", "-2", day=28)))

    result = await sync(conn_id, now=NOW + timedelta(days=1))

    assert (result.status, result.accounts, result.transactions) == (SyncStatus.SYNCED, 1, 2)


@respx.mock
async def test_with_no_known_accounts_a_locked_account_list_means_reconnect(sync, session_maker):
    mock_bank()["accounts"].mock(return_value=httpx.Response(403, json={"error": "sca_exceeded"}))
    conn_id = await make_connection(session_maker)

    with pytest.raises(ReconnectRequired):
        await sync(conn_id)


# --- tokens and failures ------------------------------------------------------------------


@respx.mock
async def test_expired_token_is_refreshed_before_reading_bank_data(sync, session_maker):
    respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(
            200, json={"access_token": "access-2", "expires_in": 3600, "token_type": "Bearer"}
        )
    )
    routes = mock_bank(token="access-2")
    conn_id = await make_connection(session_maker, expires_at=NOW - timedelta(minutes=1))

    result = await sync(conn_id)

    assert result.status == SyncStatus.SYNCED
    assert routes["accounts"].called


@respx.mock
@pytest.mark.parametrize("status", [401, 403])
async def test_revoked_bank_needs_reconnecting_and_other_banks_still_sync(
    session_maker, session, truelayer_auth, http, status
):
    revoked = await make_connection(session_maker, "ob-revoked", token="access-revoked")
    respx.get(ACCOUNTS_URL, headers={"Authorization": "Bearer access-revoked"}).mock(
        return_value=httpx.Response(status)
    )
    healthy = await make_connection(session_maker, "ob-healthy", token="access-healthy")
    mock_bank(token="access-healthy", booked=[tx("b1", "-1")])

    async with session_maker() as s:
        results_ = await sync_all(s, truelayer_auth, http, sessionmaker=session_maker, now=NOW)

    assert {r.connection_id: r.status for r in results_} == {
        revoked: SyncStatus.RECONNECT_REQUIRED,
        healthy: SyncStatus.SYNCED,
    }
    revoked_accounts = await count(session, Account, Account.connection_id == revoked)
    assert revoked_accounts == 0


@respx.mock
@pytest.mark.parametrize(
    ("failure", "status"),
    [
        (httpx.Response(503), SyncStatus.UNAVAILABLE),
        (httpx.ConnectError("down"), SyncStatus.UNAVAILABLE),
        (httpx.Response(429), SyncStatus.LIMIT_REACHED),
        (httpx.Response(200, json={"results": [{"amount": "not money"}]}), SyncStatus.FAILED),
    ],
    ids=["server-error", "unreachable", "bank-limit", "malformed"],
)
async def test_failure_part_way_writes_nothing(
    session_maker, session, truelayer_auth, http, failure, status
):
    routes = mock_bank(booked=[tx("b1", "-1")])
    routes["pending"].mock(side_effect=[failure])
    conn_id = await make_connection(session_maker)

    async with session_maker() as s:
        [result] = await sync_all(s, truelayer_auth, http, sessionmaker=session_maker, now=NOW)

    assert result.status == status
    assert await count(session, Account) == 0
    assert await count(session, Transaction) == 0
    conn = await session.get(Connection, conn_id)
    assert conn.last_synced_at is None


# --- endpoint -------------------------------------------------------------------------------


@respx.mock
async def test_a_sync_the_user_asked_for_tells_the_bank_their_ip(client, session_maker):
    now = datetime.now(UTC)
    routes = mock_bank(balance_at=now.isoformat())
    await make_connection(session_maker, expires_at=now + timedelta(hours=1))

    await client.post("/api/sync", headers={"CF-Connecting-IP": "203.0.113.42"})

    for route in routes.values():
        assert route.calls.last.request.headers["X-PSU-IP"] == "203.0.113.42"


@respx.mock
async def test_sync_endpoint_reports_each_bank(client, session_maker):
    now = datetime.now(UTC)
    mock_bank(booked=[tx("b1", "-1")], balance_at=now.isoformat())
    conn_id = await make_connection(session_maker, expires_at=now + timedelta(hours=1))

    response = await client.post("/api/sync")

    assert response.status_code == 200
    [result] = response.json()
    assert result["connection_id"] == conn_id
    assert result["bank"] == "first-direct"
    assert result["status"] == "synced"
    assert result["transactions"] == 1
    async with session_maker() as session:
        cached = await session.scalar(
            select(ForecastCache.days).where(ForecastCache.currency == "GBP")
        )
    assert cached == 30  # the default forecast is ready before anyone asks for it
