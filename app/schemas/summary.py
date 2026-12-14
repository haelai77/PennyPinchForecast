"""Response models for GET /summary. Amounts are signed: negative is money out."""

from decimal import Decimal

from pydantic import BaseModel


class CategoryTotal(BaseModel):
    """Money spent in one category over the month."""

    category: str
    total: Decimal  # negative: money spent in this category
    count: int


class CurrencySummary(BaseModel):
    """One month's totals and current balances in one currency."""

    currency: str
    balance: Decimal  # bank accounts' newest balances (cash you can spend)
    investments: Decimal  # investment accounts' newest value (e.g. Trading 212 at market prices)
    money_in: Decimal
    money_out: Decimal  # negative
    net: Decimal
    spending_by_category: list[CategoryTotal]  # biggest spend first


class MonthSummary(BaseModel):
    """A month's summary, split by currency."""

    month: str  # YYYY-MM
    currencies: list[CurrencySummary]  # one entry per currency; never summed across them
