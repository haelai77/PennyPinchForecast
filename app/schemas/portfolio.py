"""Response models for /portfolio. Amounts are in pounds."""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class DayValue(BaseModel):
    day: date
    value: Decimal  # cash plus holdings at that day's prices
    cash: Decimal


class PortfolioHistory(BaseModel):
    account_id: int
    days: list[DayValue]  # oldest first


class RebuildOut(BaseModel):
    account_id: int
    first_day: date
    last_day: date
    days: int
    rebuilt_value: Decimal  # the last day's rebuilt value…
    live_value: Decimal  # …should be close to what Trading 212 says now
    holdings_mismatches: list[str]  # empty when rebuilt shares equal Trading 212's positions
