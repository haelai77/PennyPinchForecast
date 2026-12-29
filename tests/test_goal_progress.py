"""The counting behind the rings and the download, against numbers worked out by hand.

16 June 2027, the usual day here, is a Wednesday: its week started on the 14th and its month has 30
days. The plan is made up. Only its first three areas have anything to count."""

from collections.abc import Iterable
from datetime import date, timedelta
from typing import Any

import pytest

from app.schemas.goals import Habit, Plan, Ring
from app.services.goals import Tracker

NEW_YEAR = date(2027, 1, 1)
WEDNESDAY = date(2027, 6, 16)
ONE_DAY = timedelta(days=1)


def action(id: str, type: str, when: str = "") -> dict[str, Any]:
    """An action whose text is made from its id."""
    return {"id": id, "text": f"Do {id.replace('-', ' ')}", "type": type, "when": when}


def make_plan() -> dict[str, Any]:
    """Eight areas: Garden, Kitchen and Paper can be seen by visitors, and five can't."""
    return {
        "goal": "A tidy year",
        "areas": [
            {
                "name": "Garden",
                "sign": "A",
                "visible": True,
                "aim": "garden-pond",
                "actions": [
                    action("garden-water", "habit", "Daily"),
                    action("garden-weed", "habit", "Most days"),
                    action("garden-mow", "habit", "Weekly"),
                    action("garden-compost", "todo", "Every 2 weeks"),
                    action("garden-feed", "todo", "Monthly"),
                    action("garden-prune", "todo", "Monthly, from April"),
                    action("garden-hedge", "todo", "Quarterly"),
                    action("garden-pond", "goal", "By June"),
                ],
            },
            {
                "name": "Kitchen",
                "sign": "B",
                "visible": True,
                "aim": {"text": "Cook ten new dishes", "when": "By December"},
                "count_goals": "Dishes learned",
                "actions": [
                    action("kitchen-taste", "habit", "Daily"),
                    action("kitchen-clean", "habit", "Every Sunday"),
                    action("kitchen-menu", "habit", "Twice a week"),
                    action("kitchen-shelf", "todo", "Before 5 April"),
                    action("kitchen-knife", "todo"),
                    action("kitchen-soup", "goal", "By March"),
                    action("kitchen-bread", "goal", "By October"),
                    action("kitchen-pie", "goal"),
                ],
            },
            {
                "name": "Violin",
                "sign": "C",
                "visible": False,
                "public_name": "Hobby",
                "aim": {"text": "Play a surprise concert"},
                "count_goals": "Songs learned",
                "actions": [
                    action("violin-scales", "habit", "Daily"),
                    action("violin-lesson", "habit", "Weekly"),
                    action("violin-listen", "habit", "Each session"),
                    action("violin-notes", "habit"),
                    action("violin-tune", "todo", "Monthly"),
                    action("violin-strings", "todo"),
                    action("violin-waltz", "goal", "By May"),
                    action("violin-duet", "goal"),
                ],
            },
            *(
                {
                    "name": name,
                    "sign": name[0],
                    "aim": f"{name.lower()}-1",
                    "actions": [action(f"{name.lower()}-{n}", "habit") for n in range(1, 9)],
                }
                for name in ("Origami", "Pottery", "Quilting", "Rowing")
            ),
            {
                "name": "Paper",
                "sign": "H",
                "visible": True,
                "aim": "paper-1",
                "actions": [action(f"paper-{n}", "habit") for n in range(1, 9)],
            },
        ],
    }


Ticks = dict[str, Iterable[date]]


def on(today: date, ticks: Ticks | None = None, visible_only: bool = False) -> Tracker:
    """The plan on a day, with the first day of each period that was ticked."""
    kept = {id: set(periods) for id, periods in (ticks or {}).items()}
    return Tracker(Plan.model_validate(make_plan()), 2027, kept, today, visible_only)


def ring(t: Tracker, name: str) -> Ring:
    """One ring by name."""
    return next(r for r in t.rings() if r.name == name)


def habit(t: Tracker, id: str) -> Habit | None:
    """How one habit went."""
    return next((h for h in t.habits if h.id == id), None)


def days(first: date, last: date, step: int = 1) -> set[date]:
    """Every day, or every `step` days, from first to last."""
    return {first + n * ONE_DAY for n in range(0, (last - first).days + 1, step)}


# --- the rings


def test_the_rings_and_their_order() -> None:
    assert [(r.name, r.done, r.total) for r in on(WEDNESDAY).rings()] == [
        ("Habits today", 0, 4),
        ("Habits this week", 0, 5),
        ("To dos this month", 0, 5),
        ("One-off to dos", 0, 3),
        ("Dishes learned", 0, 3),
        ("Songs learned", 0, 2),
        ("Consistency", None, None),
    ]


def test_visitors_get_rings_over_the_visible_areas_only() -> None:
    assert [(r.name, r.total) for r in on(WEDNESDAY, visible_only=True).rings()] == [
        ("Habits today", 3),
        ("Habits this week", 3),
        ("To dos this month", 4),
        ("One-off to dos", 2),
        ("Dishes learned", 3),
        ("Consistency", None),
    ]


def test_habits_today_counts_todays_ticks_only() -> None:
    ticks = {"garden-water": [WEDNESDAY], "garden-weed": [WEDNESDAY - ONE_DAY]}
    r = ring(on(WEDNESDAY, ticks), "Habits today")
    assert (r.done, r.share, r.expected, r.note) == (1, 0.25, None, None)
    assert r.actions == ["garden-water", "garden-weed", "kitchen-taste", "violin-scales"]
    assert [(b.label, b.done) for b in r.history] == [
        ("Thu", 0),
        ("Fri", 0),
        ("Sat", 0),
        ("Sun", 0),
        ("Mon", 0),
        ("Tue", 1),
    ]


def test_habits_this_week_should_be_spread_over_it() -> None:
    """By Wednesday 2 of 7 days are over, so 1 of the 5 should be done (5 x 2/7 = 1.4)."""
    behind = ring(on(WEDNESDAY), "Habits this week")
    assert (behind.expected, behind.note) == (0.2, "1 behind")
    done = ring(on(WEDNESDAY, {"garden-mow": [date(2027, 6, 14)]}), "Habits this week")
    assert (done.done, done.share, done.note) == (1, 0.2, "On track")
    monday = ring(on(date(2027, 6, 14)), "Habits this week")
    assert (monday.expected, monday.note) == (None, "On track")
    # Six days of seven: 5 x 6/7 = 4.3.
    assert ring(on(date(2027, 6, 20)), "Habits this week").note == "4 behind"


def test_to_dos_this_month_counts_two_weekly_monthly_and_quarterly_ones() -> None:
    """Half of June is over, so 2 of the 5 should be done (2.5, rounded down)."""
    ticks = {
        "garden-compost": [date(2027, 6, 7)],  # this fortnight
        "garden-feed": [date(2027, 5, 1)],  # last month
        "garden-hedge": [date(2027, 4, 1)],  # this quarter
    }
    r = ring(on(WEDNESDAY, ticks), "To dos this month")
    assert (r.done, r.total, r.expected, r.note) == (2, 5, 0.4, "On track")
    assert ring(on(WEDNESDAY), "To dos this month").note == "2 behind"
    # Each month as it stood on its last day: feeding was only done in May.
    assert [(b.label, b.done, b.total) for b in r.history] == [
        ("Jan", 0, 4),
        ("Feb", 0, 4),
        ("Mar", 0, 4),
        ("Apr", 1, 5),
        ("May", 2, 5),
    ]


def test_monthly_from_april_does_not_count_before_april() -> None:
    before, after = on(date(2027, 3, 31)), on(date(2027, 4, 1))
    assert "garden-prune" not in ring(before, "To dos this month").actions
    assert ring(before, "To dos this month").total == 4
    assert "garden-prune" in ring(after, "To dos this month").actions
    assert ring(after, "To dos this month").total == 5
    # On the 1st, what ended yesterday had not started either.
    assert "garden-prune" not in after.progress().yesterday.actions
    assert "garden-prune" in on(date(2027, 5, 1)).progress().yesterday.actions


def test_one_offs_say_what_is_overdue() -> None:
    """Soup was due by 31 March and the shelf by 4 April."""
    assert ring(on(date(2027, 3, 31)), "Dishes learned").note is None
    assert ring(on(date(2027, 4, 1)), "Dishes learned").note == "1 overdue"
    assert ring(on(date(2027, 4, 4)), "One-off to dos").note is None
    assert ring(on(date(2027, 4, 5)), "One-off to dos").note == "1 overdue"
    late = ring(on(WEDNESDAY, {"kitchen-soup": [NEW_YEAR]}), "Dishes learned")
    assert (late.done, late.total, late.share, late.note) == (1, 3, 1 / 3, None)
    assert (late.expected, late.per, late.history) == (None, None, [])


def test_history_stops_at_the_start_of_the_year() -> None:
    """The week that 1 January falls in counts from its Monday; nothing before it does."""
    r = ring(on(date(2027, 1, 13), {"garden-mow": [date(2026, 12, 28)]}), "Habits this week")
    assert [(b.label, b.done) for b in r.history] == [("28 Dec", 1), ("4 Jan", 0)]
    assert len(ring(on(WEDNESDAY), "Habits this week").history) == 6


def test_a_ring_with_nothing_to_count_is_empty_not_an_error() -> None:
    plan = make_plan()
    for area in plan["areas"]:
        for a in area["actions"]:
            a["when"], a["type"] = "", "habit"
    for r in Tracker(Plan.model_validate(plan), 2027, {}, WEDNESDAY).rings():
        assert (r.share, r.expected) == (None, None)


# --- what starts afresh


@pytest.mark.parametrize(
    ("id", "period", "last_day"),
    [
        ("garden-water", WEDNESDAY, WEDNESDAY),
        ("garden-mow", date(2027, 6, 14), date(2027, 6, 20)),
        ("garden-compost", date(2027, 6, 7), date(2027, 6, 20)),
        ("garden-feed", date(2027, 6, 1), date(2027, 6, 30)),
        ("garden-hedge", date(2027, 4, 1), date(2027, 6, 30)),
    ],
    ids=["daily", "weekly", "every 2 weeks", "monthly", "quarterly"],
)
def test_a_tick_lasts_until_its_period_ends(id: str, period: date, last_day: date) -> None:
    ticks = {id: [period]}
    assert id in on(period, ticks).progress().done
    assert id in on(last_day, ticks).progress().done
    after = on(last_day + ONE_DAY, ticks).progress()
    assert id not in after.done
    assert id in after.yesterday.actions and id in after.yesterday.done


@pytest.mark.parametrize("today", [NEW_YEAR, WEDNESDAY, date(2027, 12, 31), date(2028, 1, 1)])
def test_a_one_off_stays_done(today: date) -> None:
    progress = on(today, {"kitchen-knife": [NEW_YEAR]}).progress()
    assert "kitchen-knife" in progress.done
    assert "kitchen-knife" not in progress.yesterday.actions


# --- before the year, and its first day


def test_before_the_year_starts_nothing_is_behind() -> None:
    p = on(date(2026, 12, 29)).progress()
    assert not p.started and p.habits == []
    assert all(r.note is None and r.expected is None and r.history == [] for r in p.rings)
    assert p.rings[-1].share is None


def test_new_years_day_does_not_ask_about_the_day_before() -> None:
    first, second = on(NEW_YEAR).progress(), on(date(2027, 1, 2)).progress()
    assert first.started and first.yesterday.actions == []
    assert second.yesterday.actions == [
        "garden-water",
        "garden-weed",
        "kitchen-taste",
        "violin-scales",
    ]


# --- consistency


def test_consistency_is_empty_until_the_first_tick() -> None:
    """On the first day a daily habit counts as it goes: one of the four is a quarter."""
    assert on(NEW_YEAR).habits == []
    assert ring(on(NEW_YEAR), "Consistency").share is None
    assert ring(on(NEW_YEAR, {"garden-water": [NEW_YEAR]}), "Consistency").share == 0.25


def test_a_daily_habit_is_out_of_28_days_and_a_weekly_one_out_of_4_weeks() -> None:
    """19 May to 15 June is the last 28 days; today isn't a miss until it's over."""
    ticks: Ticks = {
        "garden-water": days(date(2027, 5, 1), date(2027, 6, 15)) - {date(2027, 6, 10)},
        "garden-mow": [date(2027, 5, 17), date(2027, 5, 24), date(2027, 6, 7)],
    }
    t = on(WEDNESDAY, ticks)
    assert habit(t, "garden-water") == Habit(id="garden-water", done=27, out_of=28, missed=0)
    assert habit(t, "garden-mow") == Habit(id="garden-mow", done=3, out_of=4, missed=0)
    # Nine habits in all, and the other seven were never done.
    assert ring(t, "Consistency").share == pytest.approx((27 / 28 + 3 / 4) / 9)
    assert [h.id for h in t.habits][-2:] == ["garden-mow", "garden-water"]  # most missed first


def test_todays_tick_moves_the_28_days_on() -> None:
    t = on(WEDNESDAY, {"garden-water": days(date(2027, 5, 1), WEDNESDAY)})
    assert habit(t, "garden-water") == Habit(id="garden-water", done=28, out_of=28, missed=0)


def test_missing_once_is_one_and_twice_in_a_row_is_two() -> None:
    until = {"garden-water": days(date(2027, 5, 1), date(2027, 6, 14))}
    assert habit(on(WEDNESDAY, until), "garden-water").missed == 1
    assert habit(on(WEDNESDAY + ONE_DAY, until), "garden-water").missed == 2
    weekly = {"garden-mow": [date(2027, 5, 31)]}
    assert habit(on(date(2027, 6, 20), weekly), "garden-mow").missed == 1
    assert habit(on(date(2027, 6, 21), weekly), "garden-mow").missed == 2


def test_the_part_week_at_the_start_is_never_a_miss() -> None:
    """Nothing to say about a weekly habit until its first whole week is over, or it's done."""
    sunday, monday = date(2027, 1, 10), date(2027, 1, 11)
    assert habit(on(sunday), "garden-mow") is None
    assert habit(on(monday), "garden-mow").out_of == 1
    ticked = habit(on(monday, {"garden-mow": [date(2026, 12, 28)]}), "garden-mow")
    assert (ticked.done, ticked.out_of) == (1, 2)


def test_a_habit_that_starts_later_is_not_missed_before_then() -> None:
    plan = make_plan()
    plan["areas"][0]["actions"][0]["when"] = "Daily, from June"
    for today, out_of in ((date(2027, 5, 31), None), (date(2027, 6, 1), None), (WEDNESDAY, 15)):
        found = habit(Tracker(Plan.model_validate(plan), 2027, {}, today), "garden-water")
        assert (found and found.out_of) == out_of


# --- planning a week


def planned(t: Tracker, this_week: bool = False) -> dict[str, dict[str, Any]]:
    """The planned week's actions by id."""
    plan = t.week_plan(this_week)
    ids = [a.id for area in t.areas for a in area.actions]
    return dict(zip(ids, (a for area in plan["areas"] for a in area["actions"]), strict=True))


@pytest.mark.parametrize(
    ("today", "monday"),
    [
        (date(2027, 6, 13), date(2027, 6, 14)),  # a Sunday: tomorrow
        (date(2027, 6, 14), date(2027, 6, 21)),  # a Monday: a week on
        (date(2027, 6, 15), date(2027, 6, 21)),
        (date(2026, 12, 29), date(2027, 1, 4)),
    ],
)
def test_the_week_it_plans(today: date, monday: date) -> None:
    plan = on(today).week_plan()
    assert plan["plan_for"] == {"from": monday, "to": monday + 6 * ONE_DAY}
    assert plan["exported_on"] == today


@pytest.mark.parametrize("today", [date(2027, 6, 14), date(2027, 6, 16), date(2027, 6, 20)])
def test_the_rest_of_this_week(today: date) -> None:
    plan = on(today).week_plan(this_week=True)
    assert plan["plan_for"] == {"from": today, "to": date(2027, 6, 20)}


def test_this_week_leaves_out_what_is_done() -> None:
    """On Wednesday 16 June, with this week's mowing done and the garden watered today."""
    found = planned(
        on(WEDNESDAY, {"garden-mow": [date(2027, 6, 14)], "garden-water": [WEDNESDAY]}), True
    )
    assert not found["garden-mow"]["still_to_do"]
    assert found["garden-water"]["still_to_do"]  # it comes round again tomorrow
    # Due 30 June: this week, next week and the one it's in.
    assert found["garden-feed"]["weeks_left"] == 3


def test_this_week_across_the_new_year() -> None:
    """Tuesday 29 December to Sunday 3 January: a monthly to do is January's, not December's."""
    t = on(date(2026, 12, 29))
    assert t.week_plan(this_week=True)["plan_for"]["to"] == date(2027, 1, 3)
    found = planned(t, True)
    assert found["garden-water"]["still_to_do"]
    assert (found["garden-feed"]["due"], found["garden-feed"]["weeks_left"]) == (
        date(2027, 1, 31),
        5,
    )
    assert found["garden-mow"]["due"] == date(2027, 1, 3)


def test_each_action_says_what_a_planner_needs() -> None:
    plan = on(date(2027, 6, 13), {"garden-water": days(date(2027, 5, 1), date(2027, 6, 13))})
    assert planned(plan)["garden-water"] == {
        "action": "Do garden water",
        "type": "habit",
        "timing": "Daily",
        "repeats": "day",
        "still_to_do": True,
        "due": None,
        "weeks_left": None,
        "last_4_weeks": "28 of 28",
        "missed_in_a_row": 0,
    }
    areas = plan.week_plan()["areas"]
    assert [a["main_goal"] for a in areas[:2]] == ["Do garden pond", "Cook ten new dishes"]


def test_finished_things_are_not_still_to_do() -> None:
    """Planning 14 to 20 June: this month's and this quarter's are done, last week's is not."""
    ticks = {
        "garden-mow": [date(2027, 6, 7)],
        "garden-compost": [date(2027, 6, 7)],
        "garden-feed": [date(2027, 6, 1)],
        "garden-hedge": [date(2027, 4, 1)],
        "kitchen-knife": [NEW_YEAR],
    }
    found = planned(on(date(2027, 6, 13), ticks))
    done = {id for id, a in found.items() if not a["still_to_do"]}
    assert done == {"garden-compost", "garden-feed", "garden-hedge", "kitchen-knife"}


def test_something_not_started_yet_is_not_still_to_do() -> None:
    """Pruning starts on Thursday 1 April, part-way through the week from 29 March."""
    assert not planned(on(date(2027, 3, 21)))["garden-prune"]["still_to_do"]
    assert planned(on(date(2027, 3, 28)))["garden-prune"]["still_to_do"]


def test_when_a_month_ends_part_way_through_the_week() -> None:
    """The week from Monday 28 June: June's to do is due that Wednesday, or July's if it's done."""
    sunday = date(2027, 6, 27)
    feed = planned(on(sunday))["garden-feed"]
    assert (feed["due"], feed["weeks_left"], feed["still_to_do"]) == (date(2027, 6, 30), 1, True)
    feed = planned(on(sunday, {"garden-feed": [date(2027, 6, 1)]}))["garden-feed"]
    assert (feed["due"], feed["weeks_left"], feed["still_to_do"]) == (date(2027, 7, 31), 5, True)


def test_weeks_left_counts_the_planned_week() -> None:
    """Planning 14 to 20 June: 20 June is this week, 30 June two weeks later, 31 March is late."""
    found = planned(on(date(2027, 6, 13)))
    assert (found["garden-compost"]["due"], found["garden-compost"]["weeks_left"]) == (
        date(2027, 6, 20),
        1,
    )
    assert (found["garden-pond"]["due"], found["garden-pond"]["weeks_left"]) == (
        date(2027, 6, 30),
        3,
    )
    assert (found["kitchen-soup"]["due"], found["kitchen-soup"]["weeks_left"]) == (
        date(2027, 3, 31),
        0,
    )
    assert (found["kitchen-knife"]["due"], found["kitchen-knife"]["weeks_left"]) == (None, None)
