"""Response models for GET /summary. Amounts are signed: negative is money out."""

from decimal import Decimal

from pydantic import BaseModel


class CategoryTotal(BaseModel):
    category: str
    total: Decimal  # negative: money spent in this category
    count: int


class CurrencySummary(BaseModel):
    currency: str
    balance: Decimal  # bank accounts' newest balances (cash you can spend)
    investments: Decimal  # investment accounts' newest value (e.g. Trading 212 at market prices)
    money_in: Decimal
    money_out: Decimal  # negative
    net: Decimal
    spending_by_category: list[CategoryTotal]  # biggest spend first


class MonthSummary(BaseModel):
    month: str  # YYYY-MM
    currencies: list[CurrencySummary]  # one entry per currency; never summed across them
