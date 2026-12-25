"""Response models for GET /accounts."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class BalanceOut(BaseModel):
    """An account's balance at one point in time."""

    current: Decimal
    available: Decimal | None
    as_of: datetime


class PastBalances(BaseModel):
    """An account's balance a day, week, month and year before the newest sync, where known."""

    day: Decimal | None = None
    week: Decimal | None = None
    month: Decimal | None = None
    year: Decimal | None = None


class AccountOut(BaseModel):
    """One account as the API returns it."""

    id: int
    bank: str
    display_name: str
    kind: str  # "account" or "card"
    account_type: str | None
    currency: str
    balance: BalanceOut | None  # the newest snapshot; None before the first sync
    last_synced_at: datetime | None
    past: PastBalances
