"""Pydantic models for the Trading 212 responses this app reads (camelCase in the API)."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class Cash(BaseModel):
    available_to_trade: Decimal = Field(alias="availableToTrade")


class AccountSummary(BaseModel):
    """GET /equity/account/summary: what the account is worth, in its currency."""

    id: int  # the account number
    currency: str
    total_value: Decimal = Field(alias="totalValue")  # cash plus investments at market value
    cash: Cash


class CashMovement(BaseModel):
    """One item of GET /equity/history/transactions: money in or out of the account."""

    reference: str
    type: str  # DEPOSIT, WITHDRAW, FEE, TRANSFER, INTEREST_ON_FREE_CASH, LENDING_INTEREST
    amount: Decimal
    currency: str
    date_time: datetime = Field(alias="dateTime")


class CashMovementPage(BaseModel):
    items: list[CashMovement]
    next_page_path: str | None = Field(default=None, alias="nextPagePath")
