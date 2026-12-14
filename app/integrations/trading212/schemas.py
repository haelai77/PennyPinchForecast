"""Pydantic models for the Trading 212 responses this app reads (camelCase in the API)."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class Cash(BaseModel):
    """The account's cash balance."""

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


class Page[T](BaseModel):
    """One page of a history endpoint: its items and the path of the next page (None at the end)."""

    items: list[T]
    next_page_path: str | None = Field(default=None, alias="nextPagePath")


class Instrument(BaseModel):
    """What a holding is. `currency` is the price currency: GBX (pence), GBP, USD, EUR…"""

    ticker: str  # Trading 212's own code, e.g. VWRPl_EQ
    isin: str
    currency: str
    name: str | None = None


class OrderDetails(BaseModel):
    """Which way an order went and what it was for."""

    side: str  # BUY or SELL
    instrument: Instrument


class WalletImpact(BaseModel):
    """How much cash an order moved in or out of the account."""

    net_value: Decimal = Field(alias="netValue")  # GBP paid or received, always positive


class Fill(BaseModel):
    """How an order was filled. `quantity` is signed: negative for a sell."""

    id: int
    quantity: Decimal
    type: str  # TRADE, STOCK_SPLIT, …
    filled_at: datetime = Field(alias="filledAt")
    wallet_impact: WalletImpact = Field(alias="walletImpact")


class Order(BaseModel):
    """One item of GET /equity/history/orders. Cancelled orders have no fill."""

    order: OrderDetails
    fill: Fill | None = None


class Dividend(BaseModel):
    """One item of GET /equity/history/dividends. `amount` is in the account currency."""

    reference: str
    ticker: str
    amount: Decimal
    paid_on: datetime = Field(alias="paidOn")


class Position(BaseModel):
    """One item of GET /equity/positions: a holding right now."""

    instrument: Instrument
    quantity: Decimal
