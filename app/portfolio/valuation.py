"""Price daily holdings in pounds.

value(day) = cash + Σ shares × close × (1 / units per £1 of the price's currency)

Markets close at weekends and on holidays, so the last known price and rate carry forward.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.portfolio.ledger import Holdings


@dataclass(frozen=True)
class DailyValue:
    """An investment account's value at the end of one day."""

    day: date
    value: Decimal  # cash plus holdings at that day's prices, in pounds
    cash: Decimal


def value_each_day(
    holdings: Mapping[date, Holdings],
    closes: Mapping[str, Mapping[date, Decimal]],
    currencies: Mapping[str, str],
    gbp_rates: Mapping[str, Mapping[date, Decimal]],
) -> list[DailyValue]:
    """A value for each day in `holdings` (ascending days).

    `closes` is {ticker: {day: price}} in each ticker's currency (`currencies`); `gbp_rates` is
    {currency: {day: units per £1}}. Raises ValueError if a holding has no price yet.
    """
    days: Sequence[date] = sorted(holdings)
    filled_closes = {t: _carry_forward(series, days) for t, series in closes.items()}
    filled_rates = {c: _carry_forward(series, days) for c, series in gbp_rates.items()}

    values = []
    for day in days:
        held = holdings[day]
        invested = Decimal(0)
        for ticker, quantity in held.shares.items():
            price = filled_closes.get(ticker, {}).get(day)
            if price is None:
                raise ValueError(f"No price for {ticker} on or before {day}.")
            invested += quantity * price / _rate(filled_rates, currencies[ticker], day)
        values.append(DailyValue(day, held.cash + invested, held.cash))
    return values


def _carry_forward(series: Mapping[date, Decimal], days: Sequence[date]) -> dict[date, Decimal]:
    """The latest known value on or before each day; days before the first value are left out."""
    known = sorted(series.items())
    filled, last, i = {}, None, 0
    for day in days:
        while i < len(known) and known[i][0] <= day:
            last = known[i][1]
            i += 1
        if last is not None:
            filled[day] = last
    return filled


def _rate(rates: Mapping[str, Mapping[date, Decimal]], currency: str, day: date) -> Decimal:
    """Units of `currency` per £1 on `day` (1 for pounds)."""
    if currency == "GBP":
        return Decimal(1)
    rate = rates.get(currency, {}).get(day)
    if rate is None:
        raise ValueError(f"No {currency} rate on or before {day}.")
    return rate
