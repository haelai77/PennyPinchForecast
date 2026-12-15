"""Sync endpoint: copy the latest bank data from TrueLayer into the database.

The router handles HTTP only; the work happens in services/schedule.py, which also refreshes the
cached default forecast, so the next GET /forecast is instant.
"""

from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, Header
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.dependencies import get_http_client, get_trading212_client, get_truelayer_auth
from app.integrations.trading212 import Trading212Client
from app.integrations.truelayer import TrueLayerAuthClient
from app.services.schedule import sync_everything
from app.services.sync import SyncResult

router = APIRouter(tags=["Sync"])


@router.post("/sync")
async def sync(
    auth: Annotated[TrueLayerAuthClient, Depends(get_truelayer_auth)],
    http: Annotated[httpx.AsyncClient, Depends(get_http_client)],
    session: Annotated[AsyncSession, Depends(get_session)],
    trading212: Annotated[Trading212Client | None, Depends(get_trading212_client)],
    user_ip: Annotated[str | None, Header(alias="CF-Connecting-IP")] = None,
) -> list[SyncResult]:
    """Sync every connected bank, then Trading 212 if an API key is set. One result each.

    Cloudflare says where the request came from; the banks are told, as the user is here asking.
    """
    return await sync_everything(session, auth, http, trading212, user_ip)
