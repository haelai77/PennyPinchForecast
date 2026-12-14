"""Bank tokens: encrypting them for storage and keeping access tokens fresh."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.crypto import decrypt, encrypt
from app.core.db import get_sessionmaker
from app.integrations.truelayer import TrueLayerAuthClient, TrueLayerRejected, TrueLayerTokens
from app.models import Connection
from app.repositories import connections as connections_repo

# Refresh a little before expiry so a token never runs out mid-sync.
REFRESH_MARGIN = timedelta(minutes=2)
# Give up rather than hang if the connection row stays locked (e.g. by the caller's own
# uncommitted update to it).
LOCK_TIMEOUT = "10s"


class ReconnectRequired(Exception):
    """The connection can't be renewed automatically; the user must reconnect the bank."""


@dataclass(frozen=True)
class EncryptedTokens:
    """A connection's tokens, encrypted and ready to store."""

    access_token: str
    refresh_token: str | None
    access_token_expires_at: datetime


def encrypt_tokens(tokens: TrueLayerTokens) -> EncryptedTokens:
    """Encrypt TrueLayer tokens for the `connections` table."""
    refresh = tokens.refresh_token.get_secret_value() if tokens.refresh_token else None
    return EncryptedTokens(
        access_token=encrypt(tokens.access_token.get_secret_value()),
        refresh_token=encrypt(refresh) if refresh else None,
        access_token_expires_at=tokens.expires_at,
    )


async def get_valid_access_token(
    connection: Connection,
    auth: TrueLayerAuthClient,
    *,
    sessionmaker: async_sessionmaker[AsyncSession] | None = None,
    now: datetime | None = None,
) -> str:
    """Return a usable access token, refreshing and saving it first if it is about to expire.

    A refresh runs in its own short transaction, so the caller's session (and any sync work in
    it) is never committed or rolled back here. Raises ReconnectRequired when TrueLayer won't
    renew the connection; lets TrueLayerUnavailable and other TrueLayerErrors through.

    Call it before updating the connection row in your own transaction: the refresh needs that
    row's lock, and would wait for your transaction until LOCK_TIMEOUT. Refreshing lives here,
    not in TrueLayerDataClient, because it needs that lock.
    """
    if connection.access_token is None or connection.access_token_expires_at is None:
        raise ReconnectRequired("This connection has no bank tokens to refresh.")
    now = now or datetime.now(UTC)
    if _is_fresh(connection.access_token_expires_at, now):
        return decrypt(connection.access_token)

    async with (sessionmaker or get_sessionmaker())() as session:
        return await _refresh_locked(session, connection.id, auth, now)


async def _refresh_locked(
    session: AsyncSession, connection_id: int, auth: TrueLayerAuthClient, now: datetime
) -> str:
    """Refresh the token under a row lock, store the new tokens and return the access token."""
    await session.execute(text(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT}'"))
    # Lock the row so two refreshes can't both spend the same (possibly rotating) refresh token.
    locked = await connections_repo.get_connection_for_update(session, connection_id)
    if locked is None:
        raise ReconnectRequired("The connection no longer exists.")
    # Read everything needed into locals: after commit or rollback, attributes may be expired.
    label = locked.bank_name or locked.bank_id
    access_token = locked.access_token
    if _is_fresh(locked.access_token_expires_at, now):
        return decrypt(access_token)  # refreshed by another request while we waited
    if not locked.refresh_token:
        raise ReconnectRequired(f"{label} has no refresh token.")

    try:
        tokens = await auth.refresh(decrypt(locked.refresh_token))
    except TrueLayerRejected as exc:
        if exc.status_code == 401 or exc.error == "invalid_grant":
            raise ReconnectRequired(f"TrueLayer no longer accepts {label}.") from exc
        raise

    encrypted = encrypt_tokens(tokens)
    locked.access_token = encrypted.access_token
    # TrueLayer may rotate the refresh token; keep the old one otherwise.
    if encrypted.refresh_token:
        locked.refresh_token = encrypted.refresh_token
    locked.access_token_expires_at = encrypted.access_token_expires_at
    await session.commit()
    return tokens.access_token.get_secret_value()


def _is_fresh(expires_at: datetime, now: datetime) -> bool:
    """Whether the token is still valid for longer than the refresh margin."""
    return expires_at - REFRESH_MARGIN > now
