"""The goals endpoints: what visitors can and can't see, the login, ticking, and loading a plan.

The plan is the made-up one from test_goal_progress, and the day is chosen by the test."""

import json
import subprocess
import sys
from collections.abc import Callable
from datetime import UTC, date, datetime, tzinfo
from pathlib import Path
from typing import Any

import pytest
from httpx import AsyncClient, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from test_access import OTHER_KEY, access_on, token  # noqa: F401 (a fixture, used by name)
from test_goal_progress import ONE_DAY, WEDNESDAY, make_plan

from app.main import app
from app.models import GoalPlan, GoalTick
from app.repositories.analysis import QueryError, run_query
from app.routers import goals as router
from app.schemas.goals import Plan
from app.services.goals import save_plan
from scripts.load_goals import read_plan

pytestmark = pytest.mark.anyio

MINE = ["/api/goals", "/api/goals/plan", "/api/session"]


@pytest.fixture
def be() -> Callable[[date], None]:
    """Call with a day to make it today. It's WEDNESDAY until then; `client` tidies up."""

    def set_day(day: date) -> None:
        app.dependency_overrides[router.uk_today] = lambda: day

    set_day(WEDNESDAY)
    return set_day


@pytest.fixture
async def goals(client: AsyncClient, be: Callable[[date], None], session: AsyncSession) -> None:
    """The made-up plan, loaded for 2027."""
    await save_plan(session, 2027, Plan.model_validate(make_plan()))


async def tick(
    client: AsyncClient, action: str, day: date = WEDNESDAY, done: bool = True, **headers: str
) -> Response:
    """Send the form the page sends."""
    form = {"action": action, "day": day.isoformat(), "done": str(done).lower()}
    return await client.post("/api/goals/ticks", data=form, headers=headers)


async def stored(session: AsyncSession) -> list[tuple[str, date]]:
    """Every tick in the database."""
    rows = await session.execute(select(GoalTick.action, GoalTick.period).order_by(GoalTick.period))
    return [tuple(row) for row in rows]


# --- what visitors see


async def test_a_private_area_is_only_its_public_name(client: AsyncClient, goals: None) -> None:
    """Looked for in the raw reply, so it can't hide in a field no one thought of."""
    await tick(client, "violin-scales")
    body = (await client.get("/api/public/goals")).text
    private = [a for a in make_plan()["areas"] if not a.get("visible")]
    assert len(private) == 5  # Violin says so; the other four don't say, which means private
    for area in private:
        aim = area["aim"] if isinstance(area["aim"], str) else area["aim"]["text"]
        actions = [text for a in area["actions"] for text in (a["id"], a["text"])]
        for secret in [area["name"], aim, area.get("count_goals"), *actions]:
            assert secret is None or secret.lower() not in body.lower()
    empty = {"private": True, "aim": None, "actions": []}
    shown = [a for a in json.loads(body)["areas"] if a["private"]]
    assert shown == [
        {"name": "Hobby", "sign": "C", **empty},
        *({"name": "Private", "sign": sign, **empty} for sign in "OPQR"),
    ]


async def test_visitors_see_the_visible_areas(client: AsyncClient, goals: None) -> None:
    body = (await client.get("/api/public/goals")).json()
    assert (body["year"], body["goal"], body["today"]) == (2027, "A tidy year", "2027-06-16")
    assert [a["name"] for a in body["areas"] if not a["private"]] == ["Garden", "Kitchen", "Paper"]
    garden = body["areas"][0]
    assert garden["aim"] == "garden-pond"
    assert garden["actions"][-1] == {
        "id": "garden-pond",
        "text": "Do garden pond",
        "type": "goal",
        "when": "By June",
        "often": "once",
        "due": "2027-06-30",
    }


async def test_visitors_get_totals_and_nothing_about_when(client: AsyncClient, goals: None) -> None:
    for action in ("garden-water", "violin-scales", "violin-lesson", "violin-waltz"):
        assert (await tick(client, action)).status_code == 200
    body = (await client.get("/api/public/goals")).json()
    assert body.keys() == {"year", "goal", "today", "areas", "rings"}
    assert all(r.keys() == {"name", "done", "total", "share", "expected"} for r in body["rings"])
    # Only the garden's tick is counted, and only visible habits are averaged. The three daily
    # ones ran for 28 days (one had a tick today) and the three weekly ones for 4 weeks.
    assert [(r["name"], r["done"], r["total"]) for r in body["rings"]] == [
        ("Habits today", 1, 3),
        ("Habits this week", 0, 3),
        ("To dos this month", 0, 4),
        ("One-off to dos", 0, 2),
        ("Dishes learned", 0, 3),
        ("Consistency", None, None),
    ]
    assert body["rings"][-1]["share"] == pytest.approx(1 / 28 / 6)


@pytest.mark.parametrize("table", ["goal_plans", "goal_ticks"])
async def test_the_chats_sql_cannot_read_the_goals(analyst_url: str, table: str) -> None:
    with pytest.raises(QueryError, match="permission denied"):
        await run_query(analyst_url, f"SELECT * FROM public.{table}")


# --- the login


@pytest.mark.usefixtures("access_on")
@pytest.mark.parametrize(
    "bad",
    [None, token(key=OTHER_KEY), token(exp=1)],
    ids=["missing", "forged", "expired"],
)
async def test_mine_needs_a_login(
    client: AsyncClient, goals: None, session: AsyncSession, bad: str | None
) -> None:
    headers = {"Cf-Access-Jwt-Assertion": bad} if bad else {}
    replies = [await client.get(path, headers=headers) for path in MINE]
    replies.append(await tick(client, "garden-water", **headers))
    assert [r.status_code for r in replies] == [403] * 4
    assert not any("garden" in r.text.lower() for r in replies)
    assert await stored(session) == []


@pytest.mark.usefixtures("access_on")
async def test_a_login_lets_me_in(client: AsyncClient, goals: None) -> None:
    headers = {"Cf-Access-Jwt-Assertion": token()}
    assert [(await client.get(p, headers=headers)).status_code for p in MINE] == [200, 200, 204]
    assert (await tick(client, "garden-water", **headers)).status_code == 200


@pytest.mark.usefixtures("access_on")
async def test_the_public_ones_need_no_login(client: AsyncClient, goals: None) -> None:
    assert (await client.get("/api/public/goals")).status_code == 200
    assert (await client.get("/api/public/return")).status_code == 303


@pytest.mark.parametrize(
    ("origin", "status"),
    [
        ("https://evil.example", 403),
        ("https://leo-j-lai.dev.evil.example", 403),
        ("null", 403),  # a sandboxed frame or a local file
        ("https://leo-j-lai.dev", 200),
        (None, 200),  # not a browser
    ],
)
async def test_another_site_cannot_tick(
    client: AsyncClient, goals: None, session: AsyncSession, origin: str | None, status: int
) -> None:
    headers = {"Origin": origin} if origin else {}
    assert (await tick(client, "garden-water", **headers)).status_code == status
    assert len(await stored(session)) == (status == 200)


# --- my own page


async def test_my_page_has_everything(client: AsyncClient, goals: None) -> None:
    body = (await client.get("/api/goals")).json()
    assert [a["name"] for a in body["areas"]] == [a["name"] for a in make_plan()["areas"]]
    assert not any(a["private"] for a in body["areas"])
    assert body["areas"][2]["aim"] == {"text": "Play a surprise concert", "when": ""}
    assert body["progress"]["started"] and body["progress"]["done"] == []


async def test_before_anything_is_loaded(client: AsyncClient) -> None:
    for path in ("/api/goals", "/api/goals/plan", "/api/public/goals"):
        assert (await client.get(path)).status_code == 404
    assert (await tick(client, "garden-water")).status_code == 404


async def test_the_newest_year_is_shown(
    client: AsyncClient, goals: None, session: AsyncSession
) -> None:
    await save_plan(session, 2028, Plan.model_validate(make_plan() | {"goal": "A new year"}))
    assert (await client.get("/api/goals")).json()["goal"] == "A new year"


async def test_the_week_plan(client: AsyncClient, goals: None) -> None:
    """On a Wednesday it plans the week from next Monday. It opens in the browser."""
    response = await client.get("/api/goals/plan")
    shown = response.headers["content-disposition"]
    assert shown == 'inline; filename="goals-week-2027-06-21.json"'
    assert response.headers["content-type"] == "application/json; charset=utf-8"
    body = response.json()
    assert body["plan_for"] == {"from": "2027-06-21", "to": "2027-06-27"}
    assert len(body["areas"]) == 8 and all(len(a["actions"]) == 8 for a in body["areas"])


async def test_the_rest_of_this_week(client: AsyncClient, goals: None) -> None:
    body = (await client.get("/api/goals/plan?week=this")).json()
    assert body["plan_for"] == {"from": "2027-06-16", "to": "2027-06-20"}
    assert (await client.get("/api/goals/plan?week=last")).status_code == 422


async def test_the_planner_is_mine_alone(client: AsyncClient, session: AsyncSession) -> None:
    """What the planner starts with comes from the file, with plain values for the rest."""
    planner = {"work": {"end": "15:45", "commute": 35}, "rules": ["Never on a full moon"]}
    plan = make_plan() | {"planner": planner}
    await save_plan(session, 2027, Plan.model_validate(plan))
    mine = (await client.get("/api/goals")).json()["planner"]
    assert mine["work"]["start"] == "09:00" and mine["work"]["end"] == "15:45"
    assert mine["work"]["days"] == [0, 1, 2, 3, 4] and mine["climbing"]["second"] == "weekend"
    public = (await client.get("/api/public/goals")).text
    assert not any(word in public for word in ("planner", "15:45", "full moon", "commute"))


# --- ticking


async def test_ticking_twice_counts_once(
    client: AsyncClient, goals: None, session: AsyncSession
) -> None:
    await tick(client, "garden-mow")
    progress = (await tick(client, "garden-mow")).json()
    assert progress["done"] == ["garden-mow"]
    assert progress["rings"][1]["done"] == 1
    assert await stored(session) == [("garden-mow", date(2027, 6, 14))]
    assert (await client.get("/api/goals")).json()["progress"] == progress


async def test_unticking_only_affects_that_period(
    client: AsyncClient, goals: None, session: AsyncSession
) -> None:
    yesterday = WEDNESDAY - ONE_DAY
    await tick(client, "garden-water", yesterday)
    await tick(client, "garden-water")
    progress = (await tick(client, "garden-water", done=False)).json()
    assert progress["done"] == []
    assert progress["yesterday"]["done"] == ["garden-water"]
    assert await stored(session) == [("garden-water", yesterday)]
    again = await tick(client, "garden-water", done=False)
    assert (again.status_code, again.json()) == (200, progress)


@pytest.mark.parametrize(
    ("action", "day"),
    [
        ("garden-party", WEDNESDAY),
        ("garden-water", WEDNESDAY + ONE_DAY),
        ("garden-water", WEDNESDAY - 2 * ONE_DAY),
    ],
    ids=["unknown action", "tomorrow", "two days ago"],
)
async def test_what_cannot_be_ticked(
    client: AsyncClient, goals: None, session: AsyncSession, action: str, day: date
) -> None:
    assert (await tick(client, action, day)).status_code == 422
    assert (await tick(client, action, day, done=False)).status_code == 422
    assert await stored(session) == []


@pytest.mark.parametrize(
    ("today", "action", "period"),
    [
        (WEDNESDAY, "garden-water", date(2027, 6, 15)),
        (date(2027, 6, 21), "garden-mow", date(2027, 6, 14)),
        (date(2027, 7, 1), "garden-feed", date(2027, 6, 1)),
        (date(2027, 7, 1), "garden-hedge", date(2027, 4, 1)),
    ],
    ids=["a day", "last week, on a Monday", "last month, on the 1st", "last quarter"],
)
async def test_yesterday_can_still_be_ticked(
    client: AsyncClient,
    goals: None,
    session: AsyncSession,
    be: Callable[[date], None],
    today: date,
    action: str,
    period: date,
) -> None:
    be(today)
    offered = (await client.get("/api/goals")).json()["progress"]["yesterday"]
    assert action in offered["actions"] and offered["done"] == []
    progress = (await tick(client, action, today - ONE_DAY)).json()
    assert progress["yesterday"]["done"] == [action]
    assert progress["done"] == []  # the new day, week or month is still to do
    assert await stored(session) == [(action, period)]


async def test_a_new_day_starts_with_nothing_ticked(
    client: AsyncClient, goals: None, be: Callable[[date], None]
) -> None:
    for action in ("garden-water", "garden-mow", "kitchen-knife"):
        await tick(client, action)
    be(WEDNESDAY + ONE_DAY)
    done = (await client.get("/api/goals")).json()["progress"]["done"]
    assert done == ["garden-mow", "kitchen-knife"]


@pytest.mark.parametrize(
    ("utc", "today"),
    [
        ("2027-01-31 23:59:59", date(2027, 1, 31)),  # winter: the same as UTC
        ("2027-02-01 00:00:00", date(2027, 2, 1)),
        ("2027-03-28 00:00:00", date(2027, 3, 28)),  # the clocks go forward at 1am
        ("2027-03-28 22:59:59", date(2027, 3, 28)),
        ("2027-03-28 23:00:00", date(2027, 3, 29)),  # midnight is now an hour earlier
        ("2027-10-30 23:00:00", date(2027, 10, 31)),  # the clocks go back at 2am
        ("2027-10-31 23:59:59", date(2027, 10, 31)),
        ("2027-11-01 00:00:00", date(2027, 11, 1)),
    ],
)
async def test_the_day_changes_at_midnight_in_the_uk(
    monkeypatch: pytest.MonkeyPatch, utc: str, today: date
) -> None:
    class Clock(datetime):
        """A clock stopped at `utc`."""

        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:
            return datetime.fromisoformat(utc).replace(tzinfo=UTC).astimezone(tz)

    monkeypatch.setattr(router, "datetime", Clock)
    assert router.uk_today() == today


# --- loading a plan


def misspell_visible(plan: dict[str, Any]) -> None:
    """The typo that matters most: it must not quietly be ignored."""
    plan["areas"][0]["visable"] = plan["areas"][0].pop("visible")


BREAKS: dict[str, Callable[[dict[str, Any]], object]] = {
    "unknown timing": lambda p: p["areas"][0]["actions"][0].update(when="Weekley"),
    "misspelt month": lambda p: p["areas"][0]["actions"][0].update(when="By Jully"),
    "misspelt field": misspell_visible,
    "unknown type": lambda p: p["areas"][0]["actions"][0].update(type="chore"),
    "duplicate id": lambda p: p["areas"][1]["actions"][0].update(id="garden-water"),
    "seven areas": lambda p: p["areas"].pop(),
    "nine actions": lambda p: p["areas"][0]["actions"].append(
        {"id": "ninth", "text": "Ninth", "type": "todo"}
    ),
    "no actions": lambda p: p["areas"][2].update(actions=[]),
    "aim of another area": lambda p: p["areas"][0].update(aim="kitchen-pie"),
    "no year": lambda p: p.pop("year"),
}


@pytest.mark.parametrize("break_it", BREAKS.values(), ids=BREAKS)
async def test_a_broken_file_is_refused(tmp_path: Path, break_it: Callable) -> None:
    file = tmp_path / "goals.json"
    plan = {"year": 2027, **make_plan()}
    file.write_text(json.dumps(plan))
    assert read_plan(file) == (2027, Plan.model_validate(make_plan()))
    break_it(plan)
    file.write_text(json.dumps(plan))
    with pytest.raises(ValueError):
        read_plan(file)


def test_an_area_can_have_fewer_than_eight() -> None:
    plan = make_plan()
    del plan["areas"][0]["actions"][0]
    assert len(Plan.model_validate(plan).areas[0].actions) == 7


def load(file: Path, plan: dict[str, Any]) -> subprocess.CompletedProcess[str]:
    """Run the real script, on this run's database (conftest sets DATABASE_URL)."""
    file.write_text(json.dumps(plan))
    command = [sys.executable, "-m", "scripts.load_goals", str(file)]
    root = Path(__file__).resolve().parents[1]
    return subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=60)


async def test_the_script(client: AsyncClient, goals: None, tmp_path: Path) -> None:
    """Loading again rewords things and keeps their ticks; a broken file changes nothing."""
    await tick(client, "garden-water")
    plan = {"year": 2027, **make_plan()}
    plan["areas"][0]["actions"][0]["text"] = "Water the roses"
    for _ in range(2):
        ran = load(tmp_path / "goals.json", plan)
        assert ran.returncode == 0 and "3 visible to visitors" in ran.stdout
    after = (await client.get("/api/goals")).json()
    assert after["areas"][0]["actions"][0]["text"] == "Water the roses"
    assert after["progress"]["done"] == ["garden-water"]

    misspell_visible(plan)
    ran = load(tmp_path / "goals.json", plan)
    assert ran.returncode != 0 and "Nothing was loaded" in ran.stderr
    assert (await client.get("/api/goals")).json() == after


async def test_a_dropped_action_keeps_its_ticks_for_later(
    client: AsyncClient, goals: None, session: AsyncSession
) -> None:
    await tick(client, "garden-water")
    plan = make_plan()
    plan["areas"][0]["actions"][0]["id"] = "garden-sweep"
    await save_plan(session, 2027, Plan.model_validate(plan))
    assert (await client.get("/api/goals")).json()["progress"]["done"] == []
    await save_plan(session, 2027, Plan.model_validate(make_plan()))
    assert (await client.get("/api/goals")).json()["progress"]["done"] == ["garden-water"]
    assert len((await session.scalars(select(GoalPlan))).all()) == 1
