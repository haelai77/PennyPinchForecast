"""Syncing everything, when asked or on a timer, so the data stays fresh with nobody around.

The timer waits six hours after the last sync: UK open banking rules allow at most four reads a
day when the user isn't there asking.
"""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

import httpx
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.integrations.trading212 import Trading212Client
from app.integrations.truelayer import TrueLayerAuthClient
from app.repositories import connections as connections_repo
from app.services.forecast import refresh_forecast
from app.services.sync import SyncResult, SyncStatus, sync_all
from app.services.trading212 import sync_trading212

logger = logging.getLogger(__name__)

SYNC_AFTER = timedelta(hours=6)
CHECK_EVERY = timedelta(hours=1)


async def sync_everything(
    session: AsyncSession,
    auth: TrueLayerAuthClient,
    http: httpx.AsyncClient,
    trading212: Trading212Client | None,
    user_ip: str | None = None,
) -> list[SyncResult]:
    """Sync every bank, then Trading 212 if it's set up, then refresh the forecast."""
    results = await sync_all(session, auth, http, user_ip=user_ip)
    if trading212 is not None:
        results.append(await sync_trading212(session, trading212))
    await refresh_forecast(session)
    return results


async def sync_forever(
    sessionmaker: async_sessionmaker[AsyncSession],
    auth: TrueLayerAuthClient,
    http: httpx.AsyncClient,
    trading212: Trading212Client | None,
) -> None:
    """Sync whenever the last sync is six hours old, until cancelled. Errors are logged."""
    last_try = None
    while True:
        try:
            async with sessionmaker() as session:
                last_sync = await connections_repo.last_sync(session)
                # A sync that failed counts as a try too: the bank may have counted its reads.
                last = max((t for t in (last_sync, last_try) if t), default=None)
                if last is None or datetime.now(UTC) - last >= SYNC_AFTER:
                    last_try = datetime.now(UTC)
                    for result in await sync_everything(session, auth, http, trading212):
                        if result.status != SyncStatus.SYNCED:
                            logger.warning("Background sync: %s %s", result.bank, result.status)
        except Exception:
            logger.exception("The background sync failed")
        await asyncio.sleep(CHECK_EVERY.total_seconds())
