"""GET /transactions: newest first, filtered and paged with an opaque cursor."""

import base64
import binascii
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.repositories import accounts as accounts_repo
from app.repositories import transactions as transactions_repo
from app.schemas.transactions import TransactionOut, TransactionPage

router = APIRouter(tags=["Transactions"])

MAX_LIMIT = 200


@router.get("/transactions")
async def list_transactions(
    session: Annotated[AsyncSession, Depends(get_session)],
    account_id: int | None = None,
    since: Annotated[date | None, Query(alias="from", description="Inclusive, UTC")] = None,
    until: Annotated[date | None, Query(alias="to", description="Inclusive, UTC")] = None,
    include_pending: bool = True,
    limit: Annotated[int, Query(ge=1, le=MAX_LIMIT)] = 50,
    cursor: str | None = None,
) -> TransactionPage:
    """List transactions newest first, one page at a time; 404 for an unknown account."""
    if since and until and since > until:
        raise HTTPException(422, "'from' must be on or before 'to'.")
    if account_id is not None and not await accounts_repo.account_exists(session, account_id):
        raise HTTPException(404, f"No account with id {account_id}.")

    # One extra row tells us whether another page exists.
    rows = await transactions_repo.list_transactions(
        session,
        limit=limit + 1,
        account_id=account_id,
        since=_start_of(since) if since else None,
        until=_start_of(until + timedelta(days=1)) if until else None,
        include_pending=include_pending,
        before=_decode_cursor(cursor) if cursor else None,
    )
    page, more = rows[:limit], len(rows) > limit
    return TransactionPage(
        items=[TransactionOut.model_validate(t) for t in page],
        next_cursor=_encode_cursor(page[-1].booked_at, page[-1].id) if more else None,
    )


def _start_of(day: date) -> datetime:
    """Midnight UTC at the start of the day."""
    return datetime.combine(day, time.min, tzinfo=UTC)


def _encode_cursor(booked_at: datetime, transaction_id: int) -> str:
    """Opaque to clients: the last row's sort key, base64url-encoded."""
    raw = f"{booked_at.isoformat()}|{transaction_id}".encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def _decode_cursor(cursor: str) -> tuple[datetime, int]:
    """Read the sort key back out of a cursor; 422 if it is malformed."""
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
        booked_at, transaction_id = raw.split("|")
        return datetime.fromisoformat(booked_at), int(transaction_id)
    except (binascii.Error, UnicodeDecodeError, ValueError) as exc:
        raise HTTPException(422, "Invalid cursor. Use next_cursor from a previous page.") from exc
