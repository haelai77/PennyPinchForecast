"""Sync endpoint: copy the latest bank data from TrueLayer into the database.

The router handles HTTP only; the work happens in services/sync.py. Afterwards it refreshes the
cached default forecast, so the next GET /forecast is instant.
"""

import logging
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.dependencies import get_http_client, get_trading212_client, get_truelayer_auth
from app.integrations.trading212 import Trading212Client
from app.integrations.truelayer import TrueLayerAuthClient
from app.services.forecast import (
    DEFAULT_CURRENCY,
    DEFAULT_DAYS,
    NoForecastData,
    cached_forecast,
)
from app.services.sync import SyncResult, sync_all
from app.services.trading212 import sync_trading212

logger = logging.getLogger(__name__)
router = APIRouter(tags=["Sync"])


@router.post("/sync")
async def sync(
    auth: Annotated[TrueLayerAuthClient, Depends(get_truelayer_auth)],
    http: Annotated[httpx.AsyncClient, Depends(get_http_client)],
    session: Annotated[AsyncSession, Depends(get_session)],
    trading212: Annotated[Trading212Client | None, Depends(get_trading212_client)],
) -> list[SyncResult]:
    """Sync every connected bank, then Trading 212 if an API key is set. One result each."""
    results = await sync_all(session, auth, http)
    if trading212 is not None:
        results.append(await sync_trading212(session, trading212))
    await _refresh_forecast(session)
    return results


async def _refresh_forecast(session: AsyncSession) -> None:
    """Recompute the cached default forecast. The synced data is already committed, so a
    failure here is logged rather than failing the sync; GET /forecast will retry it."""
    try:
        await cached_forecast(session, DEFAULT_DAYS, DEFAULT_CURRENCY)
    except NoForecastData:
        pass  # nothing synced in that currency yet
    except Exception:
        await session.rollback()
        logger.exception("Refreshing the cached forecast after a sync failed")
