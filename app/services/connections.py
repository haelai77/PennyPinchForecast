"""Connecting a bank: turn an authorisation code into a stored connection."""

from dataclasses import dataclass

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.truelayer import TrueLayerAuthClient, TrueLayerDataClient
from app.models import Provider
from app.repositories import connections as connections_repo
from app.services.tokens import encrypt_tokens


@dataclass(frozen=True)
class ConnectedBank:
    """What callers need to know about a newly saved connection."""

    connection_id: int
    bank_id: str
    bank_name: str | None

    @property
    def label(self) -> str:
        return self.bank_name or self.bank_id


async def complete_connection(
    session: AsyncSession, code: str, auth: TrueLayerAuthClient, http: httpx.AsyncClient
) -> ConnectedBank:
    """Exchange the code, find out which bank it is for, and save the encrypted tokens.

    Raises TrueLayerError subclasses if TrueLayer fails; nothing is saved in that case.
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
    result = ConnectedBank(connection.id, connection.bank_id, connection.bank_name)
    await session.commit()
    return result
