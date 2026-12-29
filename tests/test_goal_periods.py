"""When goals are due: which timings are understood, and the day each kind starts afresh."""

from datetime import date, timedelta

import pytest

from app.services.goal_periods import Often, bounds, deadline, has_started, often

YEAR = 2027  # starts on a Friday; its first Monday is 4 January


@pytest.mark.parametrize(
    ("when", "every"),
    [
        ("Daily", Often.DAY),
        ("Most days", Often.DAY),
        ("Weekly", Often.WEEK),
        ("Twice a week", Often.WEEK),
        ("Every Sunday", Often.WEEK),
        ("Each session", Often.WEEK),
        ("Every 2 weeks", Often.FORTNIGHT),
        ("Monthly", Often.MONTH),
        ("Every 4th week", Often.MONTH),
        ("Monthly, from April", Often.MONTH),
        ("Quarterly", Often.QUARTER),
        ("By June", Often.ONCE),
        ("Before 5 April", Often.ONCE),
        ("", Often.ONCE),
    ],
)
def test_every_timing_is_understood(when: str, every: Often) -> None:
    assert often(when) is every


@pytest.mark.parametrize(
    "when",
    [
        "Weekley",
        "weekly",
        "By Jun",
        "By june",
        "Before 31 June",
        "Before 29 February",  # not in every year, so the page would break in most
        "Before April",
        "Monthly, from Aprl",
        "By June, from May",  # only something that repeats can start later
        "Daily, from May, from June",
    ],
)
def test_any_other_timing_is_refused(when: str) -> None:
    with pytest.raises(ValueError):
        often(when)


@pytest.mark.parametrize(
    ("when", "last_day"),
    [
        ("By February", date(2027, 2, 28)),
        ("By June", date(2027, 6, 30)),
        ("By December", date(2027, 12, 31)),
        ("Before 5 April", date(2027, 4, 4)),
        ("Before 1 March", date(2027, 2, 28)),
        ("Monthly, from April", None),
        ("Weekly", None),
        ("", None),
    ],
)
def test_the_last_day(when: str, last_day: date | None) -> None:
    assert deadline(when, YEAR) == last_day


def test_by_february_in_a_leap_year() -> None:
    assert deadline("By February", 2028) == date(2028, 2, 29)


@pytest.mark.parametrize(
    ("every", "first", "last"),
    [
        (Often.DAY, date(2027, 6, 16), date(2027, 6, 16)),
        (Often.WEEK, date(2027, 6, 14), date(2027, 6, 20)),
        (Often.WEEK, date(2026, 12, 28), date(2027, 1, 3)),  # the year starts part-way through
        (Often.WEEK, date(2027, 3, 22), date(2027, 3, 28)),  # the clocks go forward
        (Often.FORTNIGHT, date(2027, 1, 4), date(2027, 1, 17)),
        (Often.FORTNIGHT, date(2026, 12, 21), date(2027, 1, 3)),
        (Often.FORTNIGHT, date(2027, 6, 7), date(2027, 6, 20)),
        (Often.MONTH, date(2027, 2, 1), date(2027, 2, 28)),
        (Often.MONTH, date(2027, 12, 1), date(2027, 12, 31)),
        (Often.QUARTER, date(2027, 4, 1), date(2027, 6, 30)),
        (Often.QUARTER, date(2027, 10, 1), date(2027, 12, 31)),
    ],
)
def test_each_kind_starts_afresh_on_the_right_day(every: Often, first: date, last: date) -> None:
    """Every day from first to last is one period; the days either side are in others."""
    day, after = timedelta(days=1), last + timedelta(days=1)
    for n in range((after - first).days):
        assert bounds(every, first + n * day, YEAR) == (first, after)
    assert bounds(every, first - day, YEAR)[1] == first
    assert bounds(every, after, YEAR)[0] == after


@pytest.mark.parametrize("day", [date(2026, 12, 29), date(2027, 6, 16), date(2028, 1, 1)])
def test_a_one_off_has_the_whole_year(day: date) -> None:
    """The same period whenever it's ticked, so it's never reset."""
    assert bounds(Often.ONCE, day, YEAR) == (date(2027, 1, 1), date(2028, 1, 1))


def test_one_that_starts_later_waits_for_the_1st() -> None:
    assert not has_started("Monthly, from April", date(2027, 3, 31), YEAR)
    assert has_started("Monthly, from April", date(2027, 4, 1), YEAR)
    assert has_started("Monthly", date(2026, 12, 29), YEAR)
