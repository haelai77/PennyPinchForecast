"""The goals: the file they are loaded from (Plan), and what the page is sent.

Visitors get their own, smaller models. A private area leaves here as a name and nothing else, and
no tick, date or habit of mine is in them: only the rings' totals.
"""

from collections import Counter
from datetime import date, time
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    field_serializer,
    field_validator,
    model_validator,
)

from app.services.goal_periods import Often, often

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Id = Annotated[str, StringConstraints(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=60)]


class _Strict(BaseModel):
    """A misspelt field is an error, not ignored: `visible` must never be missed by a typo."""

    model_config = ConfigDict(extra="forbid")


class _Timed(_Strict):
    """Something with a timing, as worded on the page."""

    when: str = ""

    @field_validator("when")
    @classmethod
    def _is_known(cls, when: str) -> str:
        """Refuse a timing that would never come round."""
        often(when)
        return when


class Action(_Timed):
    """One square. Its ticks are stored under `id`, so the text can change and keep them."""

    id: Id
    text: Text
    type: Literal["habit", "todo", "goal"]


class Aim(_Timed):
    """An area's main goal, in its own words."""

    text: Text


class Area(_Strict):
    """Up to eight actions around one aim. Private unless it says `visible`."""

    name: Text
    sign: Annotated[str, StringConstraints(min_length=1, max_length=2)]  # its Chinese character
    visible: bool = False
    public_name: Text = "Private"  # what visitors see in its place while it's private
    aim: Aim | Id  # words of its own, or the id of the action that is the goal
    count_goals: Text | None = None  # a ring of its own, counting the goals reached
    actions: Annotated[list[Action], Field(min_length=1, max_length=8)]

    @model_validator(mode="after")
    def _aim_is_here(self) -> "Area":
        """An aim given by id must be one of this area's."""
        if isinstance(self.aim, str) and self.aim not in {a.id for a in self.actions}:
            raise ValueError(f"{self.name}: the aim {self.aim!r} isn't one of its actions")
        return self


Weekday = Annotated[int, Field(ge=0, le=6)]  # Monday is 0


class Work(_Strict):
    """When I'm at work."""

    days: list[Weekday] = [0, 1, 2, 3, 4]
    start: time = time(9)
    end: time = time(17)
    commute: Annotated[int, Field(ge=0, le=120)] = 0  # minutes each way
    first: date | None = None  # the year's first and last days of work
    last: date | None = None
    bank_holidays_off: bool = True

    @field_serializer("start", "end")
    def _to_the_minute(self, at: time) -> str:
        """As a time box on the page wants it: 09:00."""
        return f"{at:%H:%M}"


class Climbing(_Strict):
    """The two days I'd rather climb on."""

    first: Weekday = 3
    second: Weekday | Literal["weekend"] = "weekend"  # whichever of its days has more room
    hours: Annotated[float, Field(ge=0.5, le=5)] = 2


class Planner(_Strict):
    """What "Plan my week" starts with. Changes are kept in the browser; visitors never get this."""

    work: Work = Work()
    climbing: Climbing = Climbing()
    rules: list[Text] = []


class Plan(_Strict):
    """A year's goals: the middle square and the eight around it."""

    goal: Text
    areas: Annotated[list[Area], Field(min_length=8, max_length=8)]
    planner: Planner = Planner()

    @model_validator(mode="after")
    def _ids_are_unique(self) -> "Plan":
        """Two actions with one id would share their ticks."""
        counts = Counter(a.id for area in self.areas for a in area.actions)
        if twice := [id for id, n in counts.items() if n > 1]:
            raise ValueError(f"used twice: {', '.join(twice)}")
        return self


class ActionOut(Action):
    """An action, with its timing worked out."""

    often: Often
    due: date | None  # its last day, for one with a date


class AreaOut(BaseModel):
    """An area. `private` ones have a name and nothing more."""

    name: str
    sign: str
    private: bool = False
    aim: Aim | Id | None = None
    actions: list[ActionOut] = []


class RingTotal(BaseModel):
    """A ring, as anyone may see it. `share` fills it; `total` is None for Consistency, which is an
    average. `expected` is the share that should be done by now, for the notch."""

    name: str
    done: int | None = None
    total: int | None = None
    share: float | None  # 0-1, or None when there's nothing to count yet
    expected: float | None = None


class PublicGoalsOut(BaseModel):
    """GET /public/goals: what visitors see."""

    year: int
    goal: str
    today: date
    areas: list[AreaOut]
    rings: list[RingTotal]


class Bar(BaseModel):
    """One past day, week or month."""

    label: str
    done: int
    total: int


class Ring(RingTotal):
    """A ring with what's behind it."""

    note: str | None = None  # "2 behind", "On track"
    per: Literal["days", "weeks", "months"] | None = None  # what `history` is in
    history: list[Bar] = []  # up to six, oldest first
    actions: list[str] = []  # what it counts


class Habit(BaseModel):
    """How a daily or weekly habit went over the last four weeks."""

    id: str
    done: int
    out_of: int
    missed: int  # in a row, up to now: one is fine, two or more is slipping


class Yesterday(BaseModel):
    """What ended at midnight, for ticking off late: daily habits, and weekly or monthly ones when
    their week or month did."""

    day: date
    actions: list[str]
    done: list[str]


class Progress(BaseModel):
    """Everything that changes with a tick."""

    today: date
    started: bool  # whether the goals' year has begun
    done: list[str]  # ticked for the period we're in
    yesterday: Yesterday
    rings: list[Ring]
    habits: list[Habit]  # most often missed first


class GoalsOut(BaseModel):
    """GET /goals: everything, for me."""

    year: int
    goal: str
    areas: list[AreaOut]
    progress: Progress
    planner: Planner


class TickIn(BaseModel):
    """POST /goals/ticks."""

    action: str
    day: date
    done: bool
