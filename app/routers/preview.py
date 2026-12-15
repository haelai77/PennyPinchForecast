"""GET /preview (mounted under /api/public, no login): the page's shape without its data."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.schemas.preview import PreviewOut
from app.services.preview import build_preview

router = APIRouter(tags=["Public"])


@router.get("/preview")
async def preview(session: Annotated[AsyncSession, Depends(get_session)]) -> PreviewOut:
    """The forecast's lines on a 0–1 scale, each account's share, when recurring payments fall
    and how many transactions there are. No amounts, names or dates.

    No parameters: visitors only get the cached default forecast, so they can't make the server
    compute forecasts on demand.
    """
    return await build_preview(session)
