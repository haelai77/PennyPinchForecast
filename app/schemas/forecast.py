"""Response model for GET /forecast. Amounts are signed: negative is money out."""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class ForecastDay(BaseModel):
    day: date
    balance: Decimal  # predicted end-of-day total


class ScheduledPayment(BaseModel):
    day: date
    payee: str  # the cleaned-up description the stream was matched on
    amount: Decimal


class ForecastOut(BaseModel):
    currency: str
    as_of: date  # the last day with a known balance for every account
    starting_balance: Decimal  # total across accounts at the end of as_of
    everyday_per_day: Decimal  # typical net flow of everything not scheduled
    days: list[ForecastDay]
    scheduled: list[ScheduledPayment]  # recurring payments expected in the forecast
    lowest: ForecastDay
    goes_below_zero: bool
