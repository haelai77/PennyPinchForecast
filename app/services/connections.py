"""Connecting a bank: turn an authorisation code into a stored connection, then import its history.

The first sync runs straight away because banks only share more than 90 days of history within
five minutes of the user approving access.
"""

from dataclasses import dataclass

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.truelayer import TrueLayerAuthClient, TrueLayerDataClient
from app.models import Provider
from app.repositories import connections as connections_repo
from app.services.sync import SyncResult, try_sync_connection
from app.services.tokens import encrypt_tokens


@dataclass(frozen=True)
class ConnectedBank:
    """What callers need to know about a newly saved connection."""

    connection_id: int
    bank_id: str
    bank_name: str | None
    first_sync: SyncResult

    @property
    def label(self) -> str:
        """The bank's name, or its id if TrueLayer gave no name."""
        return self.bank_name or self.bank_id


async def complete_connection(
    session: AsyncSession, code: str, auth: TrueLayerAuthClient, http: httpx.AsyncClient
) -> ConnectedBank:
    """Exchange the code, save the encrypted tokens, then import the full history.

    Raises TrueLayerError subclasses if the exchange or /me fails; nothing is saved in that case.
    The connection is committed before the import, so a failed import keeps it: the result's
    `first_sync` says what happened and a later sync can retry (with 90 days of history).
    """
    tokens = await auth.exchange_code(code)
    data = TrueLayerDataClient(http, tokens.access_token.get_secret_value())
    metadata = await data.me()
    encrypted = encrypt_tokens(tokens)
    connection = await connections_repo.upsert_connection(
        session,
        provider=Provider.TRUELAYER,
        bank_id=metadata.provider.provider_id,
        bank_name=metadata.provider.display_name,
        access_token=encrypted.access_token,
        refresh_token=encrypted.refresh_token,
        access_token_expires_at=encrypted.access_token_expires_at,
        consent_expires_at=metadata.consent_expires_at,
    )
    # Read before committing, so nothing depends on objects staying loaded afterwards.
    connection_id, bank_id, bank_name = connection.id, connection.bank_id, connection.bank_name
    await session.commit()

    first_sync = await try_sync_connection(
        session, connection_id, bank_name or bank_id, auth, http, full_history=True
    )
    return ConnectedBank(connection_id, bank_id, bank_name, first_sync)
