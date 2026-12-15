"""Response models for GET /transactions."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict


class TransactionOut(BaseModel):
    """One transaction as the API returns it."""

    model_config = ConfigDict(from_attributes=True)  # build straight from a Transaction row

    id: int
    account_id: int
    booked_at: datetime
    description: str
    amount: Decimal  # negative is money out
    currency: str
    category: str | None
    merchant_name: str | None
    is_pending: bool


class TransactionPage(BaseModel):
    """One page of transactions, newest first."""

    items: list[TransactionOut]
    # Pass as ?cursor= to get the next (older) page; None on the last page.
    next_cursor: str | None
    total: int  # how many transactions match the filters, across every page
