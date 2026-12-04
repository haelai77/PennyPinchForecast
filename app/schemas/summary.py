"""Response models for GET /summary. Amounts are signed: negative is money out."""

from decimal import Decimal

from pydantic import BaseModel


class CategoryTotal(BaseModel):
    category: str
    total: Decimal  # negative: money spent in this category
    count: int


class CurrencySummary(BaseModel):
    currency: str
    balance: Decimal  # sum of each account's newest current balance
    money_in: Decimal
    money_out: Decimal  # negative
    net: Decimal
    spending_by_category: list[CategoryTotal]  # biggest spend first


class MonthSummary(BaseModel):
    month: str  # YYYY-MM
    currencies: list[CurrencySummary]  # one entry per currency; never summed across them
