"""Find payments that repeat on a schedule (pay, rent, bills, subscriptions) and project them.

A stream is every transaction with the same cleaned-up description and direction (in or out).
It counts as recurring if its latest payments follow one of two patterns:

- monthly: one payment per calendar month, always within the same 7-day stretch of the month
  (e.g. rent paid by hand some time between the 1st and the 7th);
- interval: a steady gap of 7–120 days (weekly, fortnightly, four-weekly, quarterly) or about a
  year, each gap within 10% of the typical one.

Card purchases need more evidence than bills, so evenly spaced visits to a café don't count.
"""

import calendar
import re
import statistics
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from enum import StrEnum

from app.forecasting.series import Txn


class Cadence(StrEnum):
    """How a stream repeats."""

    MONTHLY = "monthly"  # a calendar day of the month
    INTERVAL = "interval"  # a fixed number of days


LOOKBACK = timedelta(days=3 * 365)  # long enough to see a yearly payment twice
RECENT = 8  # judge each stream on its latest payments only
MONTHLY_WINDOW = 7  # days of the month a monthly payment may wander over
INTERVAL_DAYS = (7, 120)  # weekly up to quarterly…
YEARLY_DAYS = (350, 380)  # …or about a year
INTERVAL_TOLERANCE = 0.10  # each gap within 10% of the typical gap (at least 1 day)
REGULAR_SHARE = 0.7  # this share of gaps must be regular
BILL_CATEGORIES = {"DIRECT_DEBIT", "STANDING_ORDER", "BILL_PAYMENT"}
STOPPED_AFTER = 1.25  # periods overdue before a stream counts as stopped
MONTH_WORDS = (
    r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|january|february|march|april"
    r"|june|july|august|september|october|november|december)\b"
)


@dataclass(frozen=True)
class Recurring:
    """A stream that is still running, with what's needed to project it."""

    key: str
    incoming: bool
    cadence: Cadence
    amount: Decimal  # median of the latest three payments
    last_day: date
    period_days: int  # the typical gap (30 for monthly)
    day_of_month: int | None  # where monthly payments land; None for interval streams
    category: str | None = None  # TrueLayer's usual transaction_category, e.g. DIRECT_DEBIT
    account_id: int | None = None  # the account it's usually paid from or into


def normalise(description: str) -> str:
    """Drop digits, punctuation and month names, so 'RENT JAN 123' matches 'Rent Feb 456'."""
    text = re.sub(r"[^a-z]+", " ", description.lower())
    return " ".join(re.sub(MONTH_WORDS, " ", text).split()[:4])


def stream_key(t: Txn) -> tuple[str, bool]:
    """Which stream a transaction belongs to: cleaned description plus direction."""
    return normalise(t.description), t.amount > 0


def detect(txns: Iterable[Txn], as_of: date) -> list[Recurring]:
    """Recurring streams still running on `as_of`, using only transactions up to that day."""
    streams: dict[tuple[str, bool], list[Txn]] = defaultdict(list)
    for t in txns:
        if as_of - LOOKBACK < t.day <= as_of and t.amount != 0:
            streams[stream_key(t)].append(t)

    found = []
    for (key, incoming), items in streams.items():
        items.sort(key=lambda t: t.day)
        recurring = _classify(key, incoming, items[-RECENT:])
        if recurring and (as_of - recurring.last_day).days <= STOPPED_AFTER * recurring.period_days:
            found.append(recurring)
    return found


def _classify(key: str, incoming: bool, items: list[Txn]) -> Recurring | None:
    """Return the stream as Recurring if its latest payments follow a schedule, else None."""
    days = [t.day for t in items]
    if not key or len(set(days)) != len(days):
        return None  # two payments on one day isn't a schedule
    is_bill = all(t.category in BILL_CATEGORIES for t in items)
    amount = statistics.median(t.amount for t in items[-3:])
    category = statistics.mode(t.category for t in items)
    account_id = statistics.mode(t.account_id for t in items)

    if len(days) >= (3 if is_bill else 4) and _is_monthly(days):
        day_of_month = _typical_day_of_month(days)
        return Recurring(
            key, incoming, Cadence.MONTHLY, amount, days[-1], 30, day_of_month, category, account_id
        )

    gaps = [(b - a).days for a, b in zip(days, days[1:], strict=False)]
    period = round(statistics.median(gaps)) if gaps else 0
    yearly = YEARLY_DAYS[0] <= period <= YEARLY_DAYS[1]
    needed = (2 if yearly else 3) if is_bill else 4
    if (yearly or INTERVAL_DAYS[0] <= period <= INTERVAL_DAYS[1]) and len(days) >= needed:
        tolerance = max(1, INTERVAL_TOLERANCE * period)
        if sum(abs(g - period) <= tolerance for g in gaps) / len(gaps) >= REGULAR_SHARE:
            return Recurring(
                key,
                incoming,
                Cadence.INTERVAL,
                amount,
                days[-1],
                period,
                None,
                category,
                account_id,
            )
    return None


def _is_monthly(days: list[date]) -> bool:
    """One payment in each calendar month (one gap allowed), all within MONTHLY_WINDOW days."""
    months = [(d.year, d.month) for d in days]
    first, last = months[0], months[-1]
    span = (last[0] - first[0]) * 12 + last[1] - first[1] + 1
    one_per_month = len(set(months)) == len(months) and span - len(months) <= 1
    return one_per_month and _stretch(days)[1] <= MONTHLY_WINDOW


def _stretch(days: list[date]) -> tuple[int, int]:
    """The stretch of the month the payments fall in: (first day of it, how many days it spans).

    The month is treated as a circle, so payments on the 30th, 31st and 1st make a 2-day
    stretch starting on the 30th, not a 30-day one. The stretch starts just after the biggest
    gap between payment days.
    """
    points = sorted({d.day for d in days})
    gaps = [b - a for a, b in zip(points, points[1:] + [points[0] + 31], strict=True)]
    biggest = gaps.index(max(gaps))
    return points[(biggest + 1) % len(points)], 31 - max(gaps)


def _typical_day_of_month(days: list[date]) -> int:
    """The median payment day, counted from the start of the stretch (so 30, 31, 1 → 31)."""
    start, _ = _stretch(days)
    offsets = [(d.day - start) % 31 for d in days]
    return (start - 1 + round(statistics.median(offsets))) % 31 + 1


def occurrences(item: Recurring, start: date, end: date) -> list[date]:
    """Projected dates in (start, end]. A payment that is due but late lands the next day."""
    dates = []
    due = _next_due(item, item.last_day)
    while due <= end:
        dates.append(max(due, start + timedelta(days=1)))
        due = _next_due(item, due)
    return [d for d in dates if start < d <= end]


def _next_due(item: Recurring, after: date) -> date:
    """The payment after `after`: same day next month (clamped to month end), or + period."""
    if item.cadence is Cadence.MONTHLY:
        year, month = (after.year + after.month // 12, after.month % 12 + 1)
        last_day = calendar.monthrange(year, month)[1]
        assert item.day_of_month is not None  # always set for monthly streams
        return date(year, month, min(item.day_of_month, last_day))  # 31st → 30th, 28th…
    return after + timedelta(days=item.period_days)
