"""Replay trades and cash flows, in time order, into the holdings at the end of each day."""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal


@dataclass(frozen=True)
class Trade:
    """A change in shares and the cash it cost or raised (GBP, negative is money spent)."""

    day: date
    ticker: str
    quantity: Decimal  # negative for a sell
    cash: Decimal


@dataclass(frozen=True)
class Holdings:
    """Shares held per instrument and cash left after replaying the ledger."""

    shares: dict[str, Decimal]  # only holdings with shares left
    cash: Decimal


def replay(
    trades: Iterable[Trade], cash_flows: Iterable[tuple[date, Decimal]], days: Sequence[date]
) -> dict[date, Holdings]:
    """Holdings at the end of each of `days` (ascending), counting every event up to that day."""
    shares_change: dict[date, dict[str, Decimal]] = defaultdict(lambda: defaultdict(Decimal))
    cash_change: dict[date, Decimal] = defaultdict(Decimal)
    for t in trades:
        shares_change[t.day][t.ticker] += t.quantity
        cash_change[t.day] += t.cash
    for day, amount in cash_flows:
        cash_change[day] += amount

    shares: dict[str, Decimal] = defaultdict(Decimal)
    cash = Decimal(0)
    pending = sorted(set(shares_change) | set(cash_change))  # days with events, in order
    result = {}
    for day in days:
        while pending and pending[0] <= day:  # apply everything up to the end of `day`
            event_day = pending.pop(0)
            for ticker, quantity in shares_change[event_day].items():
                shares[ticker] += quantity
            cash += cash_change[event_day]
        result[day] = Holdings({t: q for t, q in shares.items() if q != 0}, cash)
    return result
