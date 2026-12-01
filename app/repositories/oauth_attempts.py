"""Pending bank authorisations (OAuth `state`), stored hashed and consumed once.

Like all repositories, these functions don't commit; the caller decides the transaction.
"""

import hashlib
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import OAuthAttempt

OAUTH_ATTEMPT_TTL = timedelta(minutes=10)


def hash_state(state: str) -> str:
    """SHA-256 of the state, so the raw value never reaches the database."""
    return hashlib.sha256(state.encode()).hexdigest()


async def create_oauth_attempt(
    session: AsyncSession, state: str, now: datetime | None = None
) -> None:
    """Remember a pending bank authorisation, and clear out expired ones."""
    now = now or datetime.now(UTC)
    await session.execute(delete(OAuthAttempt).where(OAuthAttempt.expires_at <= now))
    session.add(OAuthAttempt(state_hash=hash_state(state), expires_at=now + OAUTH_ATTEMPT_TTL))
    await session.flush()


async def consume_oauth_attempt(
    session: AsyncSession, state: str, now: datetime | None = None
) -> bool:
    """Delete the attempt in one statement, so it can only be used once.

    Returns True only if the attempt existed and had not expired.
    """
    now = now or datetime.now(UTC)
    expires_at = await session.scalar(
        delete(OAuthAttempt)
        .where(OAuthAttempt.state_hash == hash_state(state))
        .returning(OAuthAttempt.expires_at)
    )
    return expires_at is not None and expires_at > now
