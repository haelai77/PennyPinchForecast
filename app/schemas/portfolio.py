"""Response models for /portfolio. Amounts are in pounds."""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class DayValue(BaseModel):
    """An investment account's value at the end of one day."""

    day: date
    value: Decimal  # cash plus holdings at that day's prices
    cash: Decimal


class PortfolioHistory(BaseModel):
    """An investment account's value day by day."""

    account_id: int
    days: list[DayValue]  # oldest first


class RebuildOut(BaseModel):
    """The outcome of rebuilding an investment account's history, with checks against live data."""

    account_id: int
    first_day: date
    last_day: date
    days: int
    rebuilt_value: Decimal  # the last day's rebuilt value…
    live_value: Decimal  # …should be close to what Trading 212 says now
    holdings_mismatches: list[str]  # empty when rebuilt shares equal Trading 212's positions
