"""Access tokens are refreshed shortly before expiry; failures say whether to reconnect or retry."""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

import httpx
import pytest
import respx
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.crypto import decrypt, encrypt
from app.integrations.truelayer import TrueLayerAuthClient, TrueLayerRejected, TrueLayerUnavailable
from app.integrations.truelayer.auth import TOKEN_URL
from app.models import Account, Connection
from app.services.tokens import REFRESH_MARGIN, ReconnectRequired, get_valid_access_token

pytestmark = pytest.mark.anyio

NOW = datetime(2026, 11, 22, 12, 0, tzinfo=UTC)


def refreshed(access: str = "access-2", refresh: str | None = "refresh-2") -> httpx.Response:
    """A token endpoint response; pass refresh=None for one without a refresh token."""
    body = {"access_token": access, "expires_in": 3600, "token_type": "Bearer"}
    if refresh:
        body["refresh_token"] = refresh
    return httpx.Response(200, json=body)


async def make_connection(
    session_maker: async_sessionmaker[AsyncSession],
    expires_at: datetime,
    refresh: str | None = "refresh-1",
) -> int:
    """Store a first direct connection whose token expires at `expires_at`; return its id."""
    async with session_maker() as session:
        conn = Connection(
            provider="truelayer",
            bank_id="ob-first-direct",
            bank_name="first direct",
            access_token=encrypt("access-1"),
            refresh_token=encrypt(refresh) if refresh else None,
            access_token_expires_at=expires_at,
        )
        session.add(conn)
        await session.commit()
        return conn.id


async def load(session: AsyncSession, connection_id: int) -> Connection:
    """Load from the database in the given session, as real callers would."""
    conn = await session.get(Connection, connection_id, populate_existing=True)
    assert conn is not None
    return conn


@pytest.fixture
def valid_token(
    session_maker: async_sessionmaker[AsyncSession], truelayer_auth: TrueLayerAuthClient
) -> Callable[[Connection], Awaitable[str]]:
    """A function that gets a valid access token for a connection at NOW."""

    async def call(connection: Connection) -> str:
        """Get a valid access token for the connection at NOW."""
        return await get_valid_access_token(
            connection, truelayer_auth, sessionmaker=session_maker, now=NOW
        )

    return call


async def stored_tokens(
    session_maker: async_sessionmaker[AsyncSession], connection_id: int
) -> tuple[str, str]:
    """Read the connection's decrypted access and refresh tokens from a fresh session."""
    async with session_maker() as fresh:
        conn = await load(fresh, connection_id)
        return decrypt(conn.access_token), decrypt(conn.refresh_token)


@respx.mock
async def test_token_just_outside_the_margin_is_not_refreshed(valid_token, session_maker, session):
    route = respx.post(TOKEN_URL)
    conn_id = await make_connection(session_maker, NOW + REFRESH_MARGIN + timedelta(seconds=1))

    assert await valid_token(await load(session, conn_id)) == "access-1"
    assert not route.called


@respx.mock
async def test_token_at_the_margin_is_refreshed_and_saved(valid_token, session_maker, session):
    route = respx.post(TOKEN_URL).mock(return_value=refreshed())
    conn_id = await make_connection(session_maker, NOW + REFRESH_MARGIN)

    assert await valid_token(await load(session, conn_id)) == "access-2"

    form = route.calls.last.request.content
    assert b"grant_type=refresh_token" in form
    assert b"refresh_token=refresh-1" in form
    assert await stored_tokens(session_maker, conn_id) == ("access-2", "refresh-2")


@respx.mock
async def test_refresh_token_is_kept_when_truelayer_does_not_rotate_it(
    valid_token, session_maker, session
):
    respx.post(TOKEN_URL).mock(return_value=refreshed(refresh=None))
    conn_id = await make_connection(session_maker, NOW - timedelta(seconds=5))

    await valid_token(await load(session, conn_id))

    assert await stored_tokens(session_maker, conn_id) == ("access-2", "refresh-1")


async def test_expired_token_without_refresh_token_requires_reconnect(
    valid_token, session_maker, session
):
    conn_id = await make_connection(session_maker, NOW - timedelta(seconds=5), refresh=None)

    with pytest.raises(ReconnectRequired):
        await valid_token(await load(session, conn_id))


async def test_deleted_connection_requires_reconnect(valid_token, session_maker, session):
    conn_id = await make_connection(session_maker, NOW - timedelta(seconds=5))
    conn = await load(session, conn_id)
    async with session_maker() as other:
        await other.execute(delete(Connection).where(Connection.id == conn_id))
        await other.commit()

    with pytest.raises(ReconnectRequired):
        await valid_token(conn)


@respx.mock
@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (httpx.Response(400, json={"error": "invalid_grant"}), ReconnectRequired),
        (httpx.Response(401, json={"error": "unauthorized"}), ReconnectRequired),
        (httpx.Response(400, json={"error": "invalid_client"}), TrueLayerRejected),
        (httpx.Response(502), TrueLayerUnavailable),
        (httpx.ConnectError("down"), TrueLayerUnavailable),
    ],
    ids=["invalid-grant", "unauthorized", "invalid-client", "server-error", "unreachable"],
)
async def test_failed_refresh_raises_and_keeps_stored_tokens(
    valid_token, session_maker, session, failure, expected
):
    respx.post(TOKEN_URL).mock(side_effect=[failure])
    conn_id = await make_connection(session_maker, NOW - timedelta(seconds=5))

    with pytest.raises(expected):
        await valid_token(await load(session, conn_id))

    assert await stored_tokens(session_maker, conn_id) == ("access-1", "refresh-1")


@respx.mock
async def test_failed_refresh_leaves_the_callers_session_alone(valid_token, session_maker, session):
    """A sync mid-way through its own work must keep that work and its loaded objects."""
    respx.post(TOKEN_URL).mock(side_effect=[httpx.Response(502)])
    conn_id = await make_connection(session_maker, NOW - timedelta(seconds=5))
    conn = await load(session, conn_id)
    pending = Account(
        connection_id=conn_id,
        provider_account_id="acc-1",
        kind="account",
        display_name="Current",
        currency="GBP",
    )
    session.add(pending)
    await session.flush()

    with pytest.raises(TrueLayerUnavailable):
        await valid_token(conn)

    assert conn.bank_name == "first direct"  # still loaded: no rollback expired it
    assert pending in session
    await session.commit()  # the caller's work still commits


@respx.mock
async def test_refresh_token_is_redacted_from_error_logs(
    valid_token, session_maker, session, caplog
):
    respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(
            400, json={"error": "invalid_request", "error_description": "bad token refresh-1"}
        )
    )
    conn_id = await make_connection(session_maker, NOW - timedelta(seconds=5))

    with (
        caplog.at_level(logging.WARNING, logger="app.integrations.truelayer.auth"),
        pytest.raises(TrueLayerRejected),
    ):
        await valid_token(await load(session, conn_id))

    assert "refresh-1" not in caplog.text
    assert "[REDACTED]" in caplog.text


@respx.mock
async def test_concurrent_refreshes_spend_the_refresh_token_once(valid_token, session_maker):
    route = respx.post(TOKEN_URL).mock(return_value=refreshed())
    conn_id = await make_connection(session_maker, NOW - timedelta(seconds=5))

    async def refresh_in_own_session() -> str:
        """Load the connection in a new session and get a valid token for it."""
        async with session_maker() as s:
            return await valid_token(await load(s, conn_id))

    tokens = await asyncio.gather(refresh_in_own_session(), refresh_in_own_session())

    assert tokens == ["access-2", "access-2"]
    assert route.call_count == 1  # the second waited for the row lock, then saw a fresh token
