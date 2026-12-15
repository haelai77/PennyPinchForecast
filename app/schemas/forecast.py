"""Response models for GET /forecast and the public preview. Amounts are signed: negative is out."""

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel


class PastDay(BaseModel):
    """The actual end-of-day total on a day before the forecast starts."""

    day: date
    balance: Decimal


class ForecastDay(BaseModel):
    """The predicted balance for one day."""

    day: date
    balance: Decimal  # predicted end-of-day total
    # 80% range from how far past forecasts were off; None with under a year and a half of history
    low: Decimal | None = None
    high: Decimal | None = None


class ScheduledPayment(BaseModel):
    """A recurring payment expected on a day in the forecast."""

    day: date
    payee: str  # the cleaned-up description the stream was matched on
    amount: Decimal
    category: str | None = None  # TrueLayer's payment type, e.g. DIRECT_DEBIT
    account_id: int | None = None  # the account it's usually paid from or into


class ForecastOut(BaseModel):
    """The balance forecast for one currency."""

    currency: str
    as_of: date  # the last day with a known balance for every account
    starting_balance: Decimal  # net worth across accounts at the end of as_of
    # Of that, how much is investments' gain over the money paid into them; held flat ahead.
    market_gain: Decimal = Decimal(0)
    everyday_per_day: Decimal  # typical net flow of everything not scheduled
    days: list[ForecastDay]
    scheduled: list[ScheduledPayment]  # recurring payments expected in the forecast
    lowest: ForecastDay  # of the rules forecast
    goes_below_zero: bool
    # Chronos-2's median with its 80% range (10th–90th percentile), for comparison with the
    # rules. None if the model file isn't installed (scripts/download_chronos.py).
    chronos: list[ForecastDay] | None = None
    history: list[PastDay] = []  # the actual total for the days before as_of, oldest first
    synced_at: datetime | None = None  # when any connection last synced successfully


class PreviewLine(BaseModel):
    """One forecast line on the preview's 0–1 scale. Item i is day i + 1 after today."""

    balance: list[float]
    low: list[float | None]  # None where the forecast has no 80% range
    high: list[float | None]


class ForecastPreviewOut(BaseModel):
    """The forecast's shape for logged-out visitors: no amounts, dates or payees.

    Every value shares one scale, 0 being the lowest on the chart and 1 the highest, so the lines
    and ranges keep their real positions relative to each other.
    """

    start: float  # today's balance on the same scale
    history: list[float]  # the days before today, oldest first
    rules: PreviewLine
    chronos: PreviewLine | None = None
