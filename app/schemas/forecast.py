"""Response model for GET /forecast. Amounts are signed: negative is money out."""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel


class ForecastDay(BaseModel):
    day: date
    balance: Decimal  # predicted end-of-day total
    # 80% range from how far past forecasts were off; None with under a year and a half of history
    low: Decimal | None = None
    high: Decimal | None = None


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
    lowest: ForecastDay  # of the rules forecast
    goes_below_zero: bool
    # Chronos-2's median with its 80% range (10th–90th percentile), for comparison with the
    # rules. None if the model file isn't installed (scripts/download_chronos.py).
    chronos: list[ForecastDay] | None = None
