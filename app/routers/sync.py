"""Sync endpoint: copy the latest bank data from TrueLayer into the database.

The router handles HTTP only; the work happens in services/sync.py.
"""

from typing import Annotated

import httpx
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.dependencies import get_http_client, get_truelayer_auth
from app.integrations.truelayer import TrueLayerAuthClient
from app.services.sync import SyncResult, sync_all

router = APIRouter(tags=["Sync"])


@router.post("/sync")
async def sync(
    auth: Annotated[TrueLayerAuthClient, Depends(get_truelayer_auth)],
    http: Annotated[httpx.AsyncClient, Depends(get_http_client)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[SyncResult]:
    """Sync every connected bank. Each result says whether that bank synced or needs attention."""
    return await sync_all(session, auth, http)
