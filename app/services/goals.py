"""The goals: loading a plan, ticking things off, and all the counting behind the rings.

Nothing is ever reset. A tick is stored against the first day of the period it covers, so a new day,
week or month starts with no ticks of its own (goal_periods.bounds).
"""

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from functools import cached_property
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import goals as goals_repo
from app.schemas.goals import (
    Action,
    ActionOut,
    Aim,
    Area,
    AreaOut,
    Bar,
    GoalsOut,
    Habit,
    Plan,
    Progress,
    PublicGoalsOut,
    Ring,
    RingTotal,
    TickIn,
    Yesterday,
)
from app.services.goal_periods import Often, bounds, deadline, has_started, often, starts

HISTORY = 6  # past days, weeks or months shown for a ring
DAYS_LOOKED_AT = 28  # for Consistency: four weeks
WEEKS_LOOKED_AT = 4
ONE_DAY = timedelta(days=1)


class NoGoals(Exception):
    """No goals have been loaded yet."""


class BadTick(Exception):
    """An action that isn't in the plan, or a day that can't be ticked now."""


@dataclass
class Tracker:
    """A plan and its ticks, as they stand on a day. `visible_only` leaves out the private areas."""

    plan: Plan
    year: int
    ticks: dict[str, set[date]]
    today: date
    visible_only: bool = False

    @property
    def start(self) -> date:
        """The day counting starts."""
        return date(self.year, 1, 1)

    @cached_property
    def areas(self) -> list[Area]:
        """The areas that count."""
        return [a for a in self.plan.areas if a.visible or not self.visible_only]

    @cached_property
    def actions(self) -> list[Action]:
        """Every action that counts."""
        return [action for area in self.areas for action in area.actions]

    def bounds(self, action: Action, day: date) -> tuple[date, date]:
        """The period of this action that `day` is in."""
        return bounds(often(action.when), day, self.year)

    def is_done(self, action: Action, day: date) -> bool:
        """Whether it was ticked in the period `day` is in."""
        return self.bounds(action, day)[0] in self.ticks.get(action.id, ())

    # --- the rings

    def rings(self) -> list[Ring]:
        """All of them, in the order they're drawn."""

        def comes_round(*when: Often) -> Callable[[Action], bool]:
            return lambda a: often(a.when) in when

        once = comes_round(Often.ONCE)
        return [
            self._repeating("Habits today", Often.DAY, "days", comes_round(Often.DAY)),
            self._repeating("Habits this week", Often.WEEK, "weeks", comes_round(Often.WEEK)),
            self._repeating(
                "To dos this month",
                Often.MONTH,
                "months",
                comes_round(Often.FORTNIGHT, Often.MONTH, Often.QUARTER),
            ),
            self._one_off(
                "One-off to dos", [a for a in self.actions if once(a) and a.type == "todo"]
            ),
            *(
                self._one_off(area.count_goals, [a for a in area.actions if a.type == "goal"])
                for area in self.areas
                if area.count_goals
            ),
            self._consistency(),
        ]

    def _repeating(
        self, name: str, every: Often, per: str, counts: Callable[[Action], bool]
    ) -> Ring:
        """A ring that starts again each day, week or month."""
        actions = self._live(counts, self.today)
        done, total = self._tally(actions, self.today), len(actions)
        first, after = bounds(every, self.today, self.year)
        first = max(first, self.start)
        want = None
        if every is not Often.DAY and self.today >= self.start:
            # Spread evenly over the period: how many should have been done by last night.
            want = total * (self.today - first).days // (after - first).days
        return Ring(
            name=name,
            done=done,
            total=total,
            share=done / total if total else None,
            expected=want / total if want else None,
            note=None if want is None else _behind(want - done),
            per=per,
            history=self._history(every, counts),
            actions=[a.id for a in actions],
        )

    def _one_off(self, name: str, actions: list[Action]) -> Ring:
        """A ring that fills up once, over the year."""
        actions = [a for a in actions if has_started(a.when, self.today, self.year)]
        done = self._tally(actions, self.today)
        past = [a for a in actions if (due := deadline(a.when, self.year)) and due < self.today]
        late = len(past) - self._tally(past, self.today)
        return Ring(
            name=name,
            done=done,
            total=len(actions),
            share=done / len(actions) if actions else None,
            note=f"{late} overdue" if late else None,
            actions=[a.id for a in actions],
        )

    def _consistency(self) -> Ring:
        """The average of how often each habit was done."""
        shares = [h.done / h.out_of for h in self.habits]
        return Ring(name="Consistency", share=sum(shares) / len(shares) if shares else None)

    def _live(self, counts: Callable[[Action], bool], day: date) -> list[Action]:
        """The actions a ring counts on a day, without any that start later in the year."""
        return [a for a in self.actions if counts(a) and has_started(a.when, day, self.year)]

    def _tally(self, actions: Iterable[Action], day: date) -> int:
        """How many were done in the period `day` is in."""
        return sum(self.is_done(a, day) for a in actions)

    def _history(self, every: Often, counts: Callable[[Action], bool]) -> list[Bar]:
        """The last few whole periods, oldest first."""
        bars: list[Bar] = []
        day = bounds(every, self.today, self.year)[0] - ONE_DAY
        while len(bars) < HISTORY and day >= self.start:
            first = bounds(every, day, self.year)[0]
            actions = self._live(counts, day)
            label = {Often.DAY: f"{day:%a}", Often.WEEK: f"{first.day} {first:%b}"}.get(
                every, f"{day:%b}"
            )
            bars.insert(0, Bar(label=label, done=self._tally(actions, day), total=len(actions)))
            day = first - ONE_DAY
        return bars

    # --- how steady each habit is

    @cached_property
    def habits(self) -> list[Habit]:
        """Every daily and weekly habit over the last four weeks, the most missed first.

        Today, or this week, only counts once it's ticked, so nothing is a miss before it's over.
        The first day counts as it goes, and a part week at the start is never a miss. Empty until
        the first tick."""
        found = [
            habit
            for a in self.actions
            if a.type == "habit" and often(a.when) in (Often.DAY, Often.WEEK)
            if has_started(a.when, self.today, self.year) and (habit := self._habit(a))
        ]
        if self.today <= self.start and not any(h.done for h in found):
            return []
        return sorted(found, key=lambda h: h.done / h.out_of)

    def _habit(self, action: Action) -> Habit | None:
        """One habit's hits and misses since it started, newest first."""
        first = min(self.today, starts(action.when, self.year))
        daily = often(action.when) is Often.DAY
        hits: list[bool] = []
        begins = self.bounds(action, self.today)[0]
        if self.is_done(action, self.today):
            hits.append(True)
        elif daily and self.today <= self.start:
            hits.append(False)
        while len(hits) < (DAYS_LOOKED_AT if daily else WEEKS_LOOKED_AT):
            ends = begins
            begins = self.bounds(action, ends - ONE_DAY)[0]
            done = self.is_done(action, begins)
            if begins < first:
                if ends > first and done:
                    hits.append(True)
                break
            hits.append(done)
        if not hits:
            return None
        missed = hits.index(True) if True in hits else len(hits)
        return Habit(id=action.id, done=sum(hits), out_of=len(hits), missed=missed)

    # --- what the page is sent

    def progress(self) -> Progress:
        """Everything that changes with a tick."""
        yesterday = self.today - ONE_DAY
        ended = [
            a
            for a in self.actions
            if yesterday >= self.start  # nothing counts before the year begins
            and often(a.when) is not Often.ONCE
            and has_started(a.when, yesterday, self.year)
            and self.bounds(a, yesterday)[1] == self.today
        ]
        return Progress(
            today=self.today,
            started=self.today >= self.start,
            done=[a.id for a in self.actions if self.is_done(a, self.today)],
            yesterday=Yesterday(
                day=yesterday,
                actions=[a.id for a in ended],
                done=[a.id for a in ended if self.is_done(a, yesterday)],
            ),
            rings=self.rings(),
            habits=self.habits,
        )

    def area_out(self, area: Area) -> AreaOut:
        """An area as the page draws it; a private one, for a visitor, is only its public name."""
        if self.visible_only and not area.visible:
            return AreaOut(name=area.public_name, sign=area.sign, private=True)
        return AreaOut(
            name=area.name,
            sign=area.sign,
            aim=area.aim,
            actions=[
                ActionOut(**a.model_dump(), often=often(a.when), due=deadline(a.when, self.year))
                for a in area.actions
            ],
        )

    # --- planning a week

    def week_plan(self, this_week: bool = False) -> dict[str, Any]:
        """Everything an AI needs to plan next week, or what's left of this one."""
        monday = self.today - timedelta(days=self.today.weekday())
        if not this_week:
            monday += timedelta(days=7)
        first = self.today if this_week else monday
        sunday = monday + timedelta(days=6)
        # Nothing counts before the year begins, so December isn't a month to finish things in.
        begin = max(first, self.start)
        end = max(sunday, begin)
        habits = {h.id: h for h in self.habits}

        def due(a: Action) -> date | None:
            """The last day of the period the week falls in, or the next one if that's done."""
            match often(a.when):
                case Often.ONCE:
                    return deadline(a.when, self.year)
                case Often.DAY:
                    return None
            return self.bounds(a, end if self.is_done(a, begin) else begin)[1] - ONE_DAY

        def describe(a: Action) -> dict[str, Any]:
            by, habit, every = due(a), habits.get(a.id), often(a.when)
            started = has_started(a.when, sunday, self.year)
            return {
                "action": a.text,
                "type": a.type,
                "timing": a.when or None,
                "repeats": None if every is Often.ONCE else every,
                "still_to_do": started and not (self.is_done(a, begin) and self.is_done(a, end)),
                "due": by,
                "weeks_left": max(0, (by - monday).days // 7 + 1) if by else None,
                "last_4_weeks": f"{habit.done} of {habit.out_of}" if habit else None,
                "missed_in_a_row": habit.missed if habit else None,
            }

        return {
            "title": f"Goals for {self.year}",
            "exported_on": self.today,
            "plan_for": {"from": first, "to": sunday},
            "notes": PLAN_NOTES,
            "areas": [
                {
                    "name": area.name,
                    "main_goal": _aim_text(area),
                    "actions": [describe(a) for a in area.actions],
                }
                for area in self.areas
            ],
        }


PLAN_NOTES = [
    "still_to_do is false when an action is finished for now or hasn't started yet: leave those "
    "out.",
    "due is the last day to do it, and weeks_left counts the plan_for week too. 1 means it has to "
    "happen this week, and 0 means it is late.",
    "For anything due in more than one week, don't leave it to the last week. Split the bigger "
    "ones into small steps and plan the next step now. Check my calendar for steps already "
    "planned.",
    "repeats says how often: day, week, 2 weeks, month, quarter, or null for something done once "
    "or with no set time.",
    'timing is the wording on my page, such as "Twice a week" or "Each session".',
    "last_4_weeks is how often I did it over the last 4 weeks: out of 28 for daily habits, 4 for "
    "weekly ones.",
    "missed_in_a_row is how many days (daily habits) or weeks (weekly habits) I have missed up to "
    "now. Two or more means it is slipping: plan those first. Low numbers need a better slot.",
    "A type of goal is a result: plan the habits and to dos that lead to it, not the goal itself.",
]


def _behind(by: int) -> str:
    """How a ring is going, in a few words."""
    return f"{by} behind" if by > 0 else "On track"


def _aim_text(area: Area) -> str:
    """The area's main goal, wherever it's worded."""
    if isinstance(area.aim, Aim):
        return area.aim.text
    return next(a.text for a in area.actions if a.id == area.aim)


async def load_tracker(session: AsyncSession, today: date, visible_only: bool = False) -> Tracker:
    """The newest year's goals and their ticks. NoGoals before any are loaded."""
    row = await goals_repo.newest_plan(session)
    if row is None:
        raise NoGoals
    ticks = await goals_repo.list_ticks(session, row.year)
    return Tracker(Plan.model_validate(row.plan), row.year, ticks, today, visible_only)


async def my_goals(session: AsyncSession, today: date) -> GoalsOut:
    """Everything, for me."""
    t = await load_tracker(session, today)
    areas = [t.area_out(area) for area in t.plan.areas]
    return GoalsOut(
        year=t.year,
        goal=t.plan.goal,
        areas=areas,
        progress=t.progress(),
        planner=t.plan.planner,
    )


async def public_goals(session: AsyncSession, today: date) -> PublicGoalsOut:
    """What visitors see: the visible areas, and the rings' totals over those alone."""
    t = await load_tracker(session, today, visible_only=True)
    totals = {"name", "done", "total", "share", "expected"}
    return PublicGoalsOut(
        year=t.year,
        goal=t.plan.goal,
        today=today,
        areas=[t.area_out(area) for area in t.plan.areas],
        rings=[RingTotal(**ring.model_dump(include=totals)) for ring in t.rings()],
    )


async def tick(session: AsyncSession, today: date, wanted: TickIn) -> Progress:
    """Tick something off for today or yesterday, or take the tick away, and count again."""
    t = await load_tracker(session, today)
    action = next((a for a in t.actions if a.id == wanted.action), None)
    if action is None:
        raise BadTick("There's no such action.")
    if wanted.day not in (today, today - ONE_DAY):
        raise BadTick("Only today and yesterday can be changed.")
    period = t.bounds(action, wanted.day)[0]
    await goals_repo.set_tick(session, t.year, action.id, period, wanted.done)
    await session.commit()
    periods = t.ticks.setdefault(action.id, set())
    if wanted.done:
        periods.add(period)
    else:
        periods.discard(period)
    return t.progress()


async def save_plan(session: AsyncSession, year: int, plan: Plan) -> None:
    """Store a year's goals, keeping the ticks of every action whose id is still there."""
    await goals_repo.save_plan(session, year, plan.model_dump(mode="json"))
    await session.commit()
