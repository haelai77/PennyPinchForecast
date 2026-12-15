"""Forecasts of end-of-day balance for the next `horizon` days after `as_of`.

- naive: tomorrow equals today (flat line). A benchmark.
- drift: the average daily change over the last 90 days continues (straight line). A benchmark.
- baseline: recurring payments on their projected dates, plus the typical everyday net flow
  of everything else. The forecast the app shows.

Backtested on 228 weekly start dates (see app/forecasting/README.md): the monthly-median
everyday rate and Friday paydays cut the average error and halve the bias against the earlier
clipped-daily-mean version.
"""

import statistics
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from app.forecasting import recurring
from app.forecasting.series import Txn

DRIFT_WINDOW = 90
EVERYDAY_MONTHS = 12  # the everyday rate is the median of this many recent 30-day totals
MONTH_DAYS = 30
SATURDAY = 5
BAND_COVERAGE = 0.8  # the range should contain the real balance 8 days in 10
BAND_MIN_ERRORS = 26  # past forecasts needed before a range is shown
BAND_MIN_HISTORY = 365  # each past forecast had a year of history behind it, like today's


def naive(balances: dict[date, Decimal], as_of: date, horizon: int) -> list[Decimal]:
    """Every future day has today's balance."""
    return [balances[as_of]] * horizon


def drift(balances: dict[date, Decimal], as_of: date, horizon: int) -> list[Decimal]:
    """Today's balance plus the average daily change of the last DRIFT_WINDOW days, per day."""
    start = as_of - timedelta(days=DRIFT_WINDOW)
    rate = (balances[as_of] - balances.get(start, balances[as_of])) / DRIFT_WINDOW
    return [balances[as_of] + rate * h for h in range(1, horizon + 1)]


@dataclass(frozen=True)
class BaselineForecast:
    """The baseline's path, and the pieces it was built from (to explain the line)."""

    balances: list[Decimal]
    everyday_per_day: Decimal  # net flow of non-recurring transactions per day
    items: list[recurring.Recurring]
    scheduled: dict[date, Decimal]  # projected recurring flow per day
    payments: list[tuple[date, recurring.Recurring]]  # each projected payment, on its moved day


def baseline(txns: Sequence[Txn], balance: Decimal, as_of: date, horizon: int) -> BaselineForecast:
    """Recurring items on their dates, plus the everyday rate, added day by day from `balance`."""
    history = [t for t in txns if t.day <= as_of]
    items = recurring.detect(history, as_of)
    scheduled_streams = {(i.key, i.incoming) for i in items}
    everything_else = [t for t in history if recurring.stream_key(t) not in scheduled_streams]
    everyday = _everyday_rate(everything_else, as_of)

    end = as_of + timedelta(days=horizon)
    payments = []
    for item in items:
        for day in recurring.occurrences(item, as_of, end):
            if item.incoming:
                day = _previous_weekday(day, not_before=as_of + timedelta(days=1))
            payments.append((day, item))
    scheduled: dict[date, Decimal] = {}
    for day, item in payments:
        scheduled[day] = scheduled.get(day, Decimal(0)) + item.amount

    path, running = [], balance
    for h in range(1, horizon + 1):
        running += everyday + scheduled.get(as_of + timedelta(days=h), Decimal(0))
        path.append(running)
    return BaselineForecast(path, everyday, items, scheduled, payments)


def error_band(
    txns: Sequence[Txn], balances: dict[date, Decimal], as_of: date, horizon: int
) -> tuple[list[Decimal], list[Decimal]] | None:
    """How far below and above the baseline the real balance tends to land, per day ahead.

    Replays the baseline from weekly past start dates whose 30 days have already happened and
    takes the 10th and 90th percentiles of (actual − forecast). Backtested coverage is about 80%.
    Returns (below, above) offsets to add to the forecast, or None with too little history.
    """
    first = min(balances)
    errors: list[list[Decimal]] = []
    origin = as_of - timedelta(days=horizon)
    while origin - timedelta(days=BAND_MIN_HISTORY) >= first:
        path = baseline(txns, balances[origin], origin, horizon).balances
        actual = [balances[origin + timedelta(days=h)] for h in range(1, horizon + 1)]
        errors.append([a - f for a, f in zip(actual, path, strict=True)])
        origin -= timedelta(days=7)
    if len(errors) < BAND_MIN_ERRORS:
        return None
    tail = (1 - BAND_COVERAGE) / 2
    below, above = [], []
    for h in range(horizon):
        day_errors = sorted(e[h] for e in errors)
        below.append(day_errors[int(tail * (len(day_errors) - 1))])
        above.append(day_errors[int((1 - tail) * (len(day_errors) - 1))])
    return below, above


def _everyday_rate(txns: Sequence[Txn], as_of: date) -> Decimal:
    """Typical daily net flow of everything that isn't scheduled: the median of the last 12
    thirty-day totals, divided by 30.

    Monthly totals keep lumpy flows that happen about once a month (a transfer in, a big shop)
    at their usual size, while the median ignores a truly one-off month.
    """
    totals = []
    for month in range(EVERYDAY_MONTHS):
        end = as_of - timedelta(days=MONTH_DAYS * month)
        start = end - timedelta(days=MONTH_DAYS)
        totals.append(sum((t.amount for t in txns if start < t.day <= end), Decimal(0)))
    return statistics.median(totals) / MONTH_DAYS


def _previous_weekday(day: date, not_before: date) -> date:
    """Move a weekend payday to the Friday before, as UK employers pay, but not into the past."""
    while day.weekday() >= SATURDAY and day > not_before:
        day -= timedelta(days=1)
    return day
