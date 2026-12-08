"""/portfolio: rebuild the Trading 212 account's daily value history, and read it back."""

from dataclasses import asdict
from datetime import date
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.dependencies import get_http_client, get_trading212_client
from app.integrations.market_data import MarketDataError
from app.integrations.trading212 import Trading212Client, Trading212Error
from app.models import Provider
from app.repositories import accounts as accounts_repo
from app.repositories import portfolio_values as portfolio_repo
from app.schemas.portfolio import DayValue, PortfolioHistory, RebuildOut
from app.services.portfolio import PortfolioNotSynced, rebuild_trading212

router = APIRouter(prefix="/portfolio", tags=["Portfolio"])


@router.post("/rebuild")
async def rebuild(
    session: Annotated[AsyncSession, Depends(get_session)],
    http: Annotated[httpx.AsyncClient, Depends(get_http_client)],
    trading212: Annotated[Trading212Client | None, Depends(get_trading212_client)],
) -> RebuildOut:
    """Rebuild every day's value from the order history. Takes a minute: several APIs are read."""
    if trading212 is None:
        raise HTTPException(404, "Set TRADING212_API_KEY and TRADING212_API_SECRET first.")
    try:
        result = await rebuild_trading212(session, trading212, http, today=None)
    except PortfolioNotSynced as exc:
        raise HTTPException(409, str(exc)) from exc
    except (MarketDataError, Trading212Error) as exc:
        raise HTTPException(502, str(exc)) from exc
    return RebuildOut(**asdict(result))


@router.get("/history")
async def history(
    session: Annotated[AsyncSession, Depends(get_session)],
    since: Annotated[date | None, Query(alias="from")] = None,
    until: Annotated[date | None, Query(alias="to")] = None,
) -> PortfolioHistory:
    """The Trading 212 account's value at the end of each day, oldest first."""
    account_id = await accounts_repo.find_account(session, Provider.TRADING212)
    if account_id is None:
        raise HTTPException(404, "No Trading 212 account yet: run POST /sync.")
    rows = await portfolio_repo.list_values(session, account_id, since, until)
    days = [DayValue(day=r.day, value=r.value, cash=r.cash) for r in rows]
    return PortfolioHistory(account_id=account_id, days=days)
