"""GET /accounts: every synced account with its bank and newest and recent balances."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.repositories import accounts as accounts_repo
from app.schemas.accounts import AccountOut, BalanceOut
from app.services.past_balances import past_balances

router = APIRouter(tags=["Accounts"])


@router.get("/accounts")
async def list_accounts(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> list[AccountOut]:
    """List every account with its bank, newest and recent balances, and last sync time."""
    rows = await accounts_repo.list_accounts(session)
    newest_sync = max((r.last_synced_at for r in rows if r.last_synced_at), default=None)
    return [
        AccountOut(
            id=row.account.id,
            bank=row.bank,
            display_name=row.account.display_name,
            kind=row.account.kind,
            account_type=row.account.account_type,
            currency=row.account.currency,
            balance=(
                BalanceOut(
                    current=row.balance.current,
                    available=row.balance.available,
                    as_of=row.balance.as_of,
                )
                if row.balance
                else None
            ),
            last_synced_at=row.last_synced_at,
            past=await past_balances(session, row, newest_sync),
        )
        for row in rows
    ]
