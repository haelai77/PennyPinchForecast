"""Replaying trades into daily holdings, and valuing them in pounds."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.portfolio.ledger import Holdings, Trade, replay
from app.portfolio.valuation import value_each_day

D = Decimal
MON = date(2026, 1, 5)
DAYS = [MON + timedelta(days=n) for n in range(7)]  # Mon … Sun


def test_replay_tracks_shares_and_cash_day_by_day():
    trades = [
        Trade(MON, "VWRP", D("2"), D("-200")),  # buy 2 for £200
        Trade(MON + timedelta(days=2), "VWRP", D("-2"), D("210")),  # sell both for £210
    ]
    deposit_before_the_first_day = (MON - timedelta(days=3), D("500"))

    held = replay(trades, [deposit_before_the_first_day], DAYS)

    assert held[MON] == Holdings({"VWRP": D("2")}, D("300"))
    assert held[MON + timedelta(days=2)] == Holdings({}, D("510"))  # sold out: dropped
    assert held[DAYS[-1]] == held[MON + timedelta(days=2)]


def test_value_converts_currencies_and_carries_prices_over_the_weekend():
    holdings = {day: Holdings({"AAPL": D("10"), "VWRP": D("1")}, D("5")) for day in DAYS}
    closes = {
        "AAPL": {day: D("200") for day in DAYS[:5]},  # no prices at the weekend
        "VWRP": {day: D("100") for day in DAYS[:5]},  # already in pounds
    }
    rates = {"USD": {day: D("1.25") for day in DAYS[:5]}}  # $1.25 per £1

    values = value_each_day(holdings, closes, {"AAPL": "USD", "VWRP": "GBP"}, rates)

    expected = D("5") + 10 * D("200") / D("1.25") + D("100")  # £1,705
    assert [v.value for v in values] == [expected] * 7  # Sat and Sun reuse Friday's prices


def test_a_holding_without_any_price_is_an_error():
    holdings = {MON: Holdings({"NEW": D("1")}, D("0"))}

    with pytest.raises(ValueError, match="No price for NEW"):
        value_each_day(holdings, {}, {"NEW": "GBP"}, {})
