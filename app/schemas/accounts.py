"""Response models for GET /accounts."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel


class BalanceOut(BaseModel):
    current: Decimal
    available: Decimal | None
    as_of: datetime


class AccountOut(BaseModel):
    id: int
    bank: str
    display_name: str
    kind: str  # "account" or "card"
    account_type: str | None
    currency: str
    balance: BalanceOut | None  # the newest snapshot; None before the first sync
    last_synced_at: datetime | None
