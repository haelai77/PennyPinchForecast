"""Forecasts of end-of-day balance for the next `horizon` days after `as_of`.

- naive: tomorrow equals today (flat line). A benchmark.
- drift: the average daily change over the last 90 days continues (straight line). A benchmark.
- baseline: recurring payments on their projected dates, plus the typical everyday net flow
  of everything else. The forecast the app shows.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from app.forecasting import recurring
from app.forecasting.series import Txn

DRIFT_WINDOW = 90
EVERYDAY_WINDOW = 90
CLIP_PERCENTILE = 0.05  # trim each tail so one big one-off can't set the daily rate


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


def baseline(txns: Sequence[Txn], balance: Decimal, as_of: date, horizon: int) -> BaselineForecast:
    """Recurring items on their dates, plus the everyday rate, added day by day from `balance`."""
    history = [t for t in txns if t.day <= as_of]
    items = recurring.detect(history, as_of)
    scheduled_streams = {(i.key, i.incoming) for i in items}
    everything_else = [t for t in history if recurring.stream_key(t) not in scheduled_streams]
    everyday = _everyday_rate(everything_else, as_of)

    end = as_of + timedelta(days=horizon)
    scheduled: dict[date, Decimal] = {}
    for item in items:
        for day in recurring.occurrences(item, as_of, end):
            scheduled[day] = scheduled.get(day, Decimal(0)) + item.amount

    path, running = [], balance
    for h in range(1, horizon + 1):
        running += everyday + scheduled.get(as_of + timedelta(days=h), Decimal(0))
        path.append(running)
    return BaselineForecast(path, everyday, items, scheduled)


def _everyday_rate(txns: Sequence[Txn], as_of: date) -> Decimal:
    """Mean daily net flow over the window, with each day's total clipped to the 5th–95th
    percentile, so a laptop or a one-off refund doesn't become a daily habit."""
    start = as_of - timedelta(days=EVERYDAY_WINDOW)
    per_day = {start + timedelta(days=i + 1): Decimal(0) for i in range(EVERYDAY_WINDOW)}
    for t in txns:
        if start < t.day <= as_of:
            per_day[t.day] += t.amount
    values = sorted(per_day.values())
    low = values[int(CLIP_PERCENTILE * (len(values) - 1))]
    high = values[int((1 - CLIP_PERCENTILE) * (len(values) - 1))]
    clipped = [min(max(v, low), high) for v in values]
    return sum(clipped, Decimal(0)) / len(clipped)
