"""Daily history: turn transactions plus one known balance into a balance for every day.

Forecasts use the total across all connected accounts: a transfer between two of your own
accounts is money out of one and into the other, so it cancels out in the total.
"""

from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal


@dataclass(frozen=True)
class Txn:
    """The parts of a booked transaction the forecast uses. Negative amount is money out."""

    day: date
    amount: Decimal
    description: str
    category: str | None = None  # TrueLayer's transaction_category, e.g. DIRECT_DEBIT
    account_id: int | None = None  # which account it was booked on


@dataclass(frozen=True)
class AccountHistory:
    """One account's transactions and its balance at the end of `balance_day`."""

    txns: Sequence[Txn]
    balance: Decimal
    balance_day: date


def daily_flows(txns: Iterable[Txn]) -> dict[date, Decimal]:
    """Net money in minus money out, per day that had transactions."""
    flows: dict[date, Decimal] = defaultdict(Decimal)
    for t in txns:
        flows[t.day] += t.amount
    return dict(flows)


def daily_balances(
    txns: Iterable[Txn], balance: Decimal, balance_day: date, first_day: date
) -> dict[date, Decimal]:
    """End-of-day balance for every day from first_day to balance_day.

    Works backwards from one known balance: the balance at the end of day D is the known
    balance minus everything that happened after D.
    """
    flows = daily_flows(txns)
    balances = {}
    running = balance
    day = balance_day
    while day >= first_day:
        balances[day] = running
        running -= flows.get(day, Decimal(0))
        day -= timedelta(days=1)
    return dict(sorted(balances.items()))


def total_daily_balances(accounts: Sequence[AccountHistory]) -> dict[date, Decimal]:
    """End-of-day total across accounts, for the days every account has a known balance.

    Each account is rebuilt on its own and the results are added up day by day.
    """
    first_day = min(t.day for a in accounts for t in a.txns)
    last_day = min(a.balance_day for a in accounts)  # the latest day known for all accounts
    total: dict[date, Decimal] = defaultdict(Decimal)
    for a in accounts:
        for day, balance in daily_balances(a.txns, a.balance, a.balance_day, first_day).items():
            if day <= last_day:
                total[day] += balance
    return dict(sorted(total.items()))
