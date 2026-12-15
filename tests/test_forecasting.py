"""Forecast core: daily balances, recurring detection and projection, and the baseline path."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.forecasting import methods, recurring
from app.forecasting.recurring import Cadence, Recurring
from app.forecasting.series import AccountHistory, Txn, daily_balances, total_daily_balances

D = Decimal
AS_OF = date(2026, 11, 30)


def monthly(desc: str, amount: str, days: list[int], category: str | None = None) -> list[Txn]:
    """One payment a month on the given days, ending in November 2026 (latest day last)."""
    out = []
    for back, day in enumerate(reversed(days)):
        month_index = 11 - back  # November 2026, then October, …
        year, month = 2026 + (month_index - 1) // 12, (month_index - 1) % 12 + 1
        out.append(Txn(date(year, month, day), D(amount), desc, category))
    return out


def every(n_days: int, count: int, desc: str, amount: str, category: str | None = None):
    """`count` payments `n_days` apart, the last one on AS_OF."""
    return [
        Txn(AS_OF - timedelta(days=n_days * i), D(amount), desc, category) for i in range(count)
    ]


# --- daily balances -------------------------------------------------------------------------


def test_balances_are_rebuilt_backwards_from_one_known_balance():
    txns = [Txn(date(2026, 11, 2), D("-10"), "a"), Txn(date(2026, 11, 3), D("100"), "b")]

    balances = daily_balances(txns, D("500"), date(2026, 11, 3), date(2026, 11, 1))

    assert balances == {
        date(2026, 11, 1): D("410"),
        date(2026, 11, 2): D("400"),
        date(2026, 11, 3): D("500"),
    }


def test_a_transfer_between_own_accounts_cancels_out_in_the_total():
    day = date(2026, 11, 2)
    current = AccountHistory([Txn(day, D("-800"), "TO SAVINGS")], D("200"), date(2026, 11, 3))
    savings = AccountHistory([Txn(day, D("800"), "FROM CURRENT")], D("5800"), date(2026, 11, 3))

    total = total_daily_balances([current, savings])

    assert set(total.values()) == {D("6000")}  # the same every day: no money moved out


# --- recurring detection --------------------------------------------------------------------


def test_reference_numbers_punctuation_and_month_names_are_ignored():
    assert recurring.normalise("RENT JAN 2026 #123") == recurring.normalise("Rent feb 2026 #456")


def test_salary_with_a_pay_rise_stays_one_monthly_stream():
    pay = monthly("ACME LTD SALARY", "2000", [28] * 6)
    pay[-1] = Txn(pay[-1].day, D("2100"), "ACME LTD SALARY")

    [item] = recurring.detect(pay, AS_OF)

    assert (item.cadence, item.amount, item.day_of_month) == (Cadence.MONTHLY, D("2000"), 28)


def test_rent_paid_by_hand_some_time_in_the_first_week_is_monthly():
    rent = monthly("LANDLORD RENT", "-800", [1, 7, 2, 6, 1, 5])

    [item] = recurring.detect(rent, AS_OF)

    assert item.cadence is Cadence.MONTHLY
    assert 1 <= item.day_of_month <= 7


def test_payments_around_the_turn_of_the_month_land_at_month_end():
    [item] = recurring.detect(monthly("GYM", "-30", [30, 31, 1, 30, 31, 30]), AS_OF)

    assert item.cadence is Cadence.MONTHLY  # a 2-day stretch, not 30th → 1st = 29 days apart
    assert item.day_of_month in (30, 31)


@pytest.mark.parametrize(
    ("gap", "count", "expected_period"),
    [(7, 6, 7), (28, 8, 28), (91, 4, 91)],
    ids=["weekly", "four-weekly-pay", "quarterly"],
)
def test_steady_gaps_are_interval_streams(gap, count, expected_period):
    [item] = recurring.detect(every(gap, count, "PAYEE", "-50"), AS_OF)

    assert (item.cadence, item.period_days) == (Cadence.INTERVAL, expected_period)


def test_a_yearly_bill_counts_after_two_payments():
    [item] = recurring.detect(every(365, 2, "CAR INSURANCE", "-400", "DIRECT_DEBIT"), AS_OF)

    assert (item.cadence, item.period_days) == (Cadence.INTERVAL, 365)


@pytest.mark.parametrize(
    "txns",
    [
        every(365, 2, "GELATO SHOP", "-6.70", "PURCHASE"),  # two purchases a year apart
        every(70, 3, "PHO RESTAURANT", "-10.50", "PURCHASE"),  # three evenly spaced visits
        every(894, 2, "MARKET STALL", "-10.88", "PURCHASE"),  # far too long a gap
        [Txn(AS_OF - timedelta(days=d), D("-30"), "TESCO") for d in (3, 40, 41, 90, 200)],
    ],
    ids=["yearly-card-purchase", "three-card-purchases", "gap-too-long", "irregular"],
)
def test_coincidences_are_not_recurring(txns):
    assert recurring.detect(txns, AS_OF) == []


def test_a_cancelled_subscription_stops_being_recurring():
    stopped = monthly("STREAMING CO", "-9.99", [14] * 6)

    assert recurring.detect(stopped, date(2027, 1, 31)) == []  # last paid 14 Nov


# --- projection -----------------------------------------------------------------------------


def test_monthly_projection_handles_short_months_and_late_payments():
    rent = Recurring("rent", False, Cadence.MONTHLY, D("-800"), date(2027, 1, 31), 30, 31)
    assert recurring.occurrences(rent, date(2027, 1, 31), date(2027, 3, 31)) == [
        date(2027, 2, 28),  # no 31 Feb
        date(2027, 3, 31),
    ]

    late = Recurring("rent", False, Cadence.MONTHLY, D("-800"), date(2026, 10, 1), 30, 1)
    # Due 1 Nov but not seen by 5 Nov: assume it lands tomorrow, then monthly again.
    assert recurring.occurrences(late, date(2026, 11, 5), date(2026, 12, 5)) == [
        date(2026, 11, 6),
        date(2026, 12, 1),
    ]


# --- forecasts ------------------------------------------------------------------------------


def test_baseline_adds_scheduled_items_and_the_everyday_rate():
    salary = monthly("ACME SALARY", "2000", [28] * 6)
    rent = monthly("LANDLORD RENT", "-800", [1] * 6)
    coffee = [Txn(AS_OF - timedelta(days=i), D("-3"), f"CAFE {i}") for i in range(360)]

    forecast = methods.baseline(salary + rent + coffee, D("1000"), AS_OF, horizon=31)

    assert forecast.everyday_per_day == D("-3")  # coffee only: salary and rent are scheduled
    assert forecast.balances[0] == D("1000") - 800 - 3  # 1 Dec: rent and a coffee
    assert forecast.balances[-1] == D("1000") - 31 * 3 - 800 + 2000


def test_one_big_purchase_does_not_become_a_daily_habit():
    small = [Txn(AS_OF - timedelta(days=i), D("-2"), "BAKERY") for i in range(360)]
    laptop = [Txn(AS_OF - timedelta(days=10), D("-1500"), "LAPTOP SHOP")]

    rate = methods.baseline(small + laptop, D("0"), AS_OF, 1).everyday_per_day

    assert rate == D("-2")  # the median month ignores the laptop month


def test_a_lumpy_monthly_inflow_counts_at_its_usual_size():
    """A transfer in that arrives about once a month is part of normal life, not a one-off."""
    days_into_month = [3, 17, 9, 25, 5, 21, 12, 28, 7, 19, 2, 14]  # irregular: not a schedule
    monthly_top_up = [
        Txn(AS_OF - timedelta(days=30 * m + d), D("300"), "TOP UP")
        for m, d in enumerate(days_into_month)
    ]

    rate = methods.baseline(monthly_top_up, D("0"), AS_OF, 1).everyday_per_day

    assert rate == D("10")  # £300 a month, where daily clipping would have thrown it away


def test_weekend_paydays_land_on_the_friday_before():
    oct_31 = date(2026, 10, 31)
    pay = monthly("ACME SALARY", "2000", [28] * 6)  # ends on 28 Nov; shift back a month
    pay = [
        Txn(
            t.day.replace(month=t.day.month - 1) if t.day.month > 1 else t.day,
            t.amount,
            t.description,
        )
        for t in pay
    ]

    forecast = methods.baseline(pay, D("0"), oct_31, 30)

    assert forecast.scheduled == {date(2026, 11, 27): D("2000")}  # 28 Nov 2026 is a Saturday
    # Each payment is listed on that same moved day, so markers line up with the step.
    assert [day for day, _ in forecast.payments] == [date(2026, 11, 27)]


def test_drift_continues_the_average_daily_change():
    balances = {AS_OF - timedelta(days=90): D("1000"), AS_OF: D("910")}

    assert methods.drift(balances, AS_OF, 2) == [D("909"), D("908")]


def history(days: int, daily: str) -> tuple[list[Txn], dict[date, Decimal]]:
    """`days` of one identical spend per day ending on AS_OF, with the matching daily balances."""
    txns = [Txn(AS_OF - timedelta(days=i), D(daily), f"CAFE {i % 3}") for i in range(days)]
    balances = daily_balances(txns, D("1000"), AS_OF, AS_OF - timedelta(days=days - 1))
    return txns, balances


def test_the_range_comes_from_how_wrong_past_forecasts_were():
    txns, balances = history(800, "-3")  # perfectly steady spending: past forecasts were exact

    below, above = methods.error_band(txns, balances, AS_OF, 30)

    assert set(below) == set(above) == {D(0)}


def test_no_range_without_enough_history():
    txns, balances = history(400, "-3")  # too few past start dates with a year behind them

    assert methods.error_band(txns, balances, AS_OF, 30) is None
