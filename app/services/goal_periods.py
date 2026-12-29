"""When a goal is due: what its timing means ("Weekly", "By June"), and the period a day falls in.

The timing is the wording shown on the page. Only the wordings below are understood, so a typo in
the goals file is refused when it's loaded rather than quietly never coming round.
"""

import calendar
import re
from datetime import date, timedelta
from enum import StrEnum


class Often(StrEnum):
    """How often something comes round."""

    DAY = "day"
    WEEK = "week"
    FORTNIGHT = "2 weeks"
    MONTH = "month"
    QUARTER = "quarter"
    ONCE = "once"


_OFTEN = {
    "Daily": Often.DAY,
    "Most days": Often.DAY,
    "Weekly": Often.WEEK,
    "Twice a week": Often.WEEK,
    "Every Sunday": Often.WEEK,
    "Each session": Often.WEEK,
    "Every 2 weeks": Often.FORTNIGHT,
    "Monthly": Often.MONTH,
    "Every 4th week": Often.MONTH,
    "Quarterly": Often.QUARTER,
    "": Often.ONCE,
}
_MONTHS = {name: number for number, name in enumerate(calendar.month_name) if name}
_BY = re.compile(r"By ([A-Z][a-z]+)")
_BEFORE = re.compile(r"Before (\d{1,2}) ([A-Z][a-z]+)")
_FROM = re.compile(r"(.+), from ([A-Z][a-z]+)")


def often(when: str) -> Often:
    """How often `when` comes round. ValueError if the wording isn't one we know."""
    if m := _FROM.fullmatch(when):
        _month(m[2])
        every = _OFTEN.get(m[1], Often.ONCE)
        if every is Often.ONCE:
            raise ValueError(f"{when!r} can't start later: {m[1]!r} doesn't repeat")
        return every
    if when in _OFTEN:
        return _OFTEN[when]
    # Raises if it isn't a date either. 2023 has no 29 February, which not every year has.
    deadline(when, 2023)
    return Often.ONCE


def deadline(when: str, year: int) -> date | None:
    """The last day for "By June" (30 June) or "Before 5 April" (4 April); None for the rest."""
    if m := _BY.fullmatch(when):
        month = _month(m[1])
        return date(year, month, calendar.monthrange(year, month)[1])
    if m := _BEFORE.fullmatch(when):
        return date(year, _month(m[2]), int(m[1])) - timedelta(days=1)
    if when in _OFTEN or _FROM.fullmatch(when):
        return None
    raise ValueError(f"I don't know the timing {when!r}")


def starts(when: str, year: int) -> date:
    """The day it starts to count: 1 May for "Monthly, from May", and 1 January for the rest."""
    m = _FROM.fullmatch(when)
    return date(year, _month(m[2]) if m else 1, 1)


def has_started(when: str, day: date, year: int) -> bool:
    """Whether it counts yet: "Monthly, from May" doesn't until May."""
    return _FROM.fullmatch(when) is None or day >= starts(when, year)


def bounds(every: Often, day: date, year: int) -> tuple[date, date]:
    """The first day of the period `day` is in, and the first day of the next one."""
    monday = day - timedelta(days=day.weekday())
    match every:
        case Often.DAY:
            return day, day + timedelta(days=1)
        case Often.WEEK:
            return monday, monday + timedelta(days=7)
        case Often.FORTNIGHT:
            # Counted from the year's first Monday.
            first = date(year, 1, 1) + timedelta(days=-date(year, 1, 1).weekday() % 7)
            start = monday - timedelta(days=(monday - first).days % 14)
            return start, start + timedelta(days=14)
        case Often.MONTH:
            return date(day.year, day.month, 1), _months_on(date(day.year, day.month, 1), 1)
        case Often.QUARTER:
            start = date(day.year, day.month - (day.month - 1) % 3, 1)
            return start, _months_on(start, 3)
        case Often.ONCE:
            return date(year, 1, 1), date(year + 1, 1, 1)


def _month(name: str) -> int:
    """A month's number. ValueError if it's misspelt."""
    if name not in _MONTHS:
        raise ValueError(f"{name!r} isn't a month")
    return _MONTHS[name]


def _months_on(first: date, months: int) -> date:
    """The 1st, that many months after another 1st."""
    years, month = divmod(first.month - 1 + months, 12)
    return date(first.year + years, month + 1, 1)
