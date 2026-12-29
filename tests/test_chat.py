"""POST /api/chat with a fake Gemini: the tool loop, the stream and what goes wrong."""

import asyncio
import json
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
import respx
from pydantic import SecretStr
from seed import add_account, add_transactions, days
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.gemini import client as gemini_client
from app.integrations.gemini.client import URL
from app.main import app
from app.routers.chat import VISITOR_REQUESTS_AN_HOUR, VisitorCount, get_visitor_count

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def every_model_awake(monkeypatch: pytest.MonkeyPatch) -> None:
    """Each test starts with no model resting."""
    monkeypatch.setattr(gemini_client, "_busy_until", {})


@pytest.fixture
def chat_on(override_settings: Callable[..., None], analyst_url: str) -> None:
    """A key and the analyst login, as a set-up server has."""
    override_settings(
        gemini_api_key=SecretStr("test-key"),
        gemini_models=["best", "spare"],
        analyst_database_url=SecretStr(analyst_url),
    )


def says(*pieces: str) -> list[dict[str, Any]]:
    """The events of a reply that is just text."""
    return [
        {"event_type": "step.start", "index": 0, "step": {"type": "model_output"}},
        *(
            {"event_type": "step.delta", "index": 0, "delta": {"type": "text", "text": text}}
            for text in pieces
        ),
    ]


def calls(name: str, **arguments: Any) -> list[dict[str, Any]]:
    """The events of a reply that thinks, then asks for a tool, its arguments split in two."""
    text = json.dumps(arguments)
    call = {"type": "function_call", "id": "c1", "name": name, "arguments": {}}
    signature = {"type": "thought_signature", "signature": "signed"}
    return [
        {"event_type": "step.start", "index": 0, "step": {"type": "thought"}},
        {"event_type": "step.delta", "index": 0, "delta": signature},
        {"event_type": "step.start", "index": 1, "step": call},
        *(
            {
                "event_type": "step.delta",
                "index": 1,
                "delta": {"type": "arguments_delta", "arguments": part},
            }
            for part in (text[:5], text[5:])
        ),
    ]


def reply(events: list[dict[str, Any]]) -> httpx.Response:
    """A finished Gemini stream."""
    events = [*events, {"event_type": "interaction.completed"}]
    body = "".join(f"event: {e['event_type']}\ndata: {json.dumps(e)}\n\n" for e in events)
    return httpx.Response(200, text=body + "event: done\ndata: [DONE]\n\n")


def offered(request: httpx.Request) -> set[str]:
    """The tools the AI was given."""
    return {tool.get("name", tool["type"]) for tool in json.loads(request.content)["tools"]}


async def ask(client: httpx.AsyncClient, **form: str) -> list[dict[str, Any]]:
    """Ask a question and return the parts of the answer, without the model's name."""
    response = await client.post("/api/chat", data={"question": "Why?", **form})
    assert response.status_code == 200
    parts = [json.loads(e.removeprefix("data: ")) for e in response.text.split("\n\n") if e]
    return [part for part in parts if part["type"] != "model"]


@pytest.mark.usefixtures("chat_on")
@respx.mock
async def test_it_queries_then_answers(client: httpx.AsyncClient, session: AsyncSession) -> None:
    account = await add_account(session)
    await add_transactions(session, account, (datetime(2026, 1, 2, tzinfo=UTC), "-12.50"))
    sql = "SELECT sum(amount) AS total FROM transactions"
    gemini = respx.post(URL).mock(
        side_effect=[reply(calls("run_sql", sql=sql)), reply(says("You spent ", "£12.50."))]
    )

    parts = await ask(client)

    assert parts == [
        {"type": "query", "sql": sql},
        {"type": "text", "text": "You spent "},
        {"type": "text", "text": "£12.50."},
    ]
    # The second request carries the model's own steps back untouched, then the result.
    _, thought, call, result = json.loads(gemini.calls[1].request.content)["input"]
    assert thought == {"type": "thought", "signature": "signed"}
    assert call["arguments"] == {"sql": sql}
    assert result["call_id"] == "c1"
    assert json.loads(result["result"][0]["text"]) == {"columns": ["total"], "rows": [[-12.5]]}


@pytest.mark.usefixtures("chat_on")
@respx.mock
async def test_a_failed_query_is_told_to_the_ai(client: httpx.AsyncClient) -> None:
    gemini = respx.post(URL).mock(
        side_effect=[
            reply(calls("run_sql", sql="SELECT access_token FROM public.connections")),
            reply(says("I can't see that.")),
        ]
    )
    assert await ask(client) == [{"type": "text", "text": "I can't see that."}]
    result = json.loads(gemini.calls[1].request.content)["input"][-1]
    assert result["is_error"]
    assert "permission denied" in result["result"][0]["text"]


@pytest.mark.usefixtures("chat_on")
@respx.mock
async def test_a_chart_gets_its_points_from_the_query(client: httpx.AsyncClient) -> None:
    sql = "SELECT timestamptz '2026-01-01 00:00+00' AS month, 3.5 AS spent"
    chart = calls("show_chart", sql=sql, kind="bar", title="Spending", x="month", y="spent")
    respx.post(URL).mock(side_effect=[reply(chart), reply(says("Done."))])
    assert (await ask(client))[1] == {
        "type": "chart",
        "kind": "bar",
        "title": "Spending",
        "points": [{"x": "2026-01-01", "y": 3.5}],
    }


@pytest.mark.usefixtures("chat_on")
@respx.mock
async def test_showing_a_transaction_finds_its_place_in_the_list(
    client: httpx.AsyncClient, session: AsyncSession
) -> None:
    account = await add_account(session)
    dates = days(datetime(2026, 1, 1, tzinfo=UTC), 5)
    ids = await add_transactions(session, account, *((day, "-1") for day in dates))
    respx.post(URL).mock(
        side_effect=[reply(calls("show_transaction", id=ids[1])), reply(says("There."))]
    )
    page = {"type": "page", "show": "transaction", "id": ids[1], "position": 3}
    assert (await ask(client))[0] == page


@pytest.mark.usefixtures("chat_on")
@respx.mock
async def test_a_click_is_handed_to_the_browser_and_carries_on(client: httpx.AsyncClient) -> None:
    gemini = respx.post(URL).mock(
        side_effect=[reply(calls("click", number=3)), reply(says("Done."))]
    )

    (act,) = await ask(client)
    assert act["type"] == "act"
    assert [(c["name"], c["arguments"]) for c in act["calls"]] == [("click", {"number": 3})]

    done = [{"call_id": "c1", "name": "click", "result": "Clicked Reset view", "failed": False}]
    carry_on = {"steps": json.dumps(act["steps"]), "results": json.dumps(done)}
    assert await ask(client, **carry_on) == [{"type": "text", "text": "Done."}]
    # The model gets its own steps back untouched, then what the browser did.
    question, *steps, result = json.loads(gemini.calls[1].request.content)["input"]
    assert question["type"] == "user_input"
    assert steps == act["steps"]
    assert (result["call_id"], result["result"][0]["text"]) == ("c1", "Clicked Reset view")


@pytest.mark.usefixtures("chat_on")
@respx.mock
async def test_after_ten_actions_it_can_only_answer(client: httpx.AsyncClient) -> None:
    gemini = respx.post(URL).mock(
        side_effect=[reply(calls("click", number=1)), reply(says("I stopped there."))]
    )
    click = {"type": "function_call", "id": "c", "name": "click", "arguments": {"number": 1}}
    parts = await ask(client, steps=json.dumps([click] * 10))
    assert parts == [{"type": "text", "text": "I stopped there."}]  # its extra click is refused
    assert "click" not in offered(gemini.calls[0].request)


SITE = {"open": {"path": "/", "text": "Hello"}, "pages": [{"path": "/cv"}], "read": []}


@pytest.mark.usefixtures("chat_on")
@respx.mock
async def test_reading_pages_is_handed_to_the_browser(client: httpx.AsyncClient) -> None:
    gemini = respx.post(URL).mock(
        side_effect=[reply(calls("read_pages", paths=["/cv", "/projects"])), reply(says("Yes."))]
    )
    page = json.dumps(SITE)
    (act,) = await ask(client, page=page)
    assert [c["arguments"] for c in act["calls"]] == [{"paths": ["/cv", "/projects"]}]

    done = [{"call_id": "c1", "name": "read_pages", "result": "Page /cv", "failed": False}]
    carry_on = {"steps": json.dumps(act["steps"]), "results": json.dumps(done)}
    assert await ask(client, page=page, **carry_on) == [{"type": "text", "text": "Yes."}]
    result = json.loads(gemini.calls[1].request.content)["input"][-1]
    assert result["result"][0]["text"] == "Page /cv"


@pytest.mark.usefixtures("chat_on")
@respx.mock
async def test_after_three_reads_it_can_still_act_but_not_read(client: httpx.AsyncClient) -> None:
    gemini = respx.post(URL).mock(return_value=reply(says("Enough.")))
    read = {"type": "function_call", "id": "c", "name": "read_pages", "arguments": {"paths": []}}
    for times in (2, 3):
        await ask(client, page=json.dumps(SITE), steps=json.dumps([read] * times))
    before, after = (offered(call.request) for call in gemini.calls)
    assert before - after == {"read_pages"}


@pytest.mark.usefixtures("chat_on")
@respx.mock
async def test_an_older_copy_of_the_site_still_works(client: httpx.AsyncClient) -> None:
    """It sends every page's words, and doesn't know how to read more."""
    gemini = respx.post(URL).mock(return_value=reply(says("Yes.")))
    pages = [
        {"path": "/", "text": "Hi", "open": True},
        {"path": "/cv", "text": "£5", "open": False},
    ]
    await ask(client, page=json.dumps({"pages": pages}))
    request = gemini.calls[0].request
    assert "read_pages" not in offered(request)
    text = json.loads(request.content)["input"][-1]["content"][0]["text"]
    assert '"open": {"path": "/", "text": "Hi"' in text
    assert '"read": [{"path": "/cv", "text": "£5"' in text


@pytest.mark.usefixtures("chat_on")
@respx.mock
async def test_the_question_carries_the_conversation_and_the_page(
    client: httpx.AsyncClient,
) -> None:
    gemini = respx.post(URL).mock(return_value=reply(says("Yes.")))
    await ask(
        client,
        history=json.dumps([{"question": "First?", "answer": "One.", "sql": ["SELECT 1"]}]),
        page=json.dumps({"chart": {"from": "2026-01-01"}}),
    )
    body = json.loads(gemini.calls[0].request.content)
    texts = [step["content"][0]["text"] for step in body["input"]]
    assert texts[:2] == ["First?", "One."]
    assert texts[2].startswith("Why?")
    assert "2026-01-01" in texts[2]
    assert "SELECT 1" in texts[2]
    assert body["store"] is False  # asks Google not to keep it


@pytest.mark.usefixtures("chat_on")
@respx.mock
async def test_the_spare_model_answers_when_the_best_is_used_up(client: httpx.AsyncClient) -> None:
    moves = calls("open_page", path="/cv")
    gemini = respx.post(URL).mock(
        side_effect=[httpx.Response(429), reply(moves), reply(says("Hi."))]
    )
    assert (await ask(client))[-1] == {"type": "text", "text": "Hi."}
    # It stays on the spare for the rest of the question.
    models = [json.loads(c.request.content)["model"] for c in gemini.calls]
    assert models == ["best", "spare", "spare"]


@pytest.mark.usefixtures("chat_on")
@respx.mock
@pytest.mark.parametrize(("quota", "rests_all_day"), [("PerMinute", False), ("PerDay", True)])
async def test_a_model_out_of_requests_for_the_day_rests_until_the_reset(
    client: httpx.AsyncClient,
    monkeypatch: pytest.MonkeyPatch,
    quota: str,
    rests_all_day: bool,
) -> None:
    monkeypatch.setattr(gemini_client, "_seconds_to_reset", lambda: 50_000)
    refusal = httpx.Response(429, text=f"GenerateRequests{quota}PerProjectPerModel-FreeTier")
    respx.post(URL).mock(side_effect=[refusal, reply(says("Hi."))])
    await ask(client)
    rest = gemini_client._busy_until["best"] - time.monotonic()
    assert (rest > gemini_client.BEST_REST_SECONDS) is rests_all_day


@pytest.mark.usefixtures("chat_on")
@respx.mock
async def test_it_leaves_a_model_that_keeps_it_queueing(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gemini_client, "BEST_START_SECONDS", 0.01)

    async def gemini(request: httpx.Request) -> httpx.Response:
        """The best model never starts; the spare answers."""
        if json.loads(request.content)["model"] == "best":
            await asyncio.sleep(30)
        return reply(says("Hi."))

    respx.post(URL).mock(side_effect=gemini)
    assert await ask(client) == [{"type": "text", "text": "Hi."}]


@pytest.mark.usefixtures("chat_on")
@respx.mock
async def test_the_owner_is_told_which_model_answered(client: httpx.AsyncClient) -> None:
    respx.post(URL).mock(side_effect=[httpx.Response(503), reply(says("Hi."))])
    response = await client.post("/api/chat", data={"question": "Why?"})
    assert response.text.startswith('data: {"type": "model", "again": false, "model": "spare"}')


@pytest.mark.usefixtures("chat_on")
@respx.mock
async def test_a_reply_cut_off_part_way_is_started_over(client: httpx.AsyncClient) -> None:
    cut_off = reply([*says("You sp"), {"event_type": "error"}])
    respx.post(URL).mock(side_effect=[cut_off, reply(says("You spent £5."))])
    response = await client.post("/api/chat", data={"question": "Why?"})
    assert [json.loads(e.removeprefix("data: ")) for e in response.text.split("\n\n") if e] == [
        {"type": "model", "again": False, "model": "best"},
        {"type": "text", "text": "You sp"},
        {"type": "model", "again": True, "model": "spare"},
        {"type": "text", "text": "You spent £5."},
    ]


@pytest.mark.usefixtures("chat_on")
@respx.mock
async def test_with_every_model_busy_it_goes_back_to_a_dependable_one(
    client: httpx.AsyncClient,
) -> None:
    respx.post(URL).mock(side_effect=[httpx.Response(503), httpx.Response(503), reply(says("Hi."))])
    assert await ask(client) == [{"type": "text", "text": "Hi."}]


@pytest.mark.usefixtures("chat_on")
@respx.mock
async def test_with_every_model_used_up_it_says_so(client: httpx.AsyncClient) -> None:
    respx.post(URL).mock(return_value=httpx.Response(429))
    (part,) = await ask(client)
    assert part["type"] == "error"
    assert "free Gemini requests" in part["message"]


@pytest.mark.usefixtures("chat_on")
@respx.mock
async def test_it_stops_if_the_ai_never_answers(client: httpx.AsyncClient) -> None:
    respx.post(URL).mock(return_value=reply(calls("open_page", path="/cv")))
    assert (await ask(client))[-1]["type"] == "error"


async def test_without_a_key_the_chat_is_off(client: httpx.AsyncClient) -> None:
    assert (await client.post("/api/chat", data={"question": "Why?"})).status_code == 503


@pytest.fixture
def visitors_on(
    override_settings: Callable[..., None], analyst_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The visitors' chat switched on for three requests a day, none made yet."""
    override_settings(
        gemini_api_key=SecretStr("test-key"),
        gemini_models=["best"],
        analyst_database_url=SecretStr(analyst_url),
        visitor_requests_a_day=3,
    )
    count = VisitorCount()
    monkeypatch.setitem(app.dependency_overrides, get_visitor_count, lambda: count)


async def ask_as_visitor(client: httpx.AsyncClient, ip: str = "1.1.1.1") -> httpx.Response:
    """Ask the public chat a question."""
    headers = {"CF-Connecting-IP": ip}
    return await client.post("/api/public/chat", data={"question": "Why?"}, headers=headers)


@pytest.mark.usefixtures("visitors_on")
@respx.mock
async def test_a_visitor_cannot_run_sql(client: httpx.AsyncClient) -> None:
    """Even if the AI is talked into asking for it: it isn't offered, and it isn't run."""
    sql = "SELECT * FROM transactions"
    gemini = respx.post(URL).mock(
        side_effect=[reply(calls("run_sql", sql=sql)), reply(says("I can't."))]
    )

    response = await ask_as_visitor(client)

    start = 'data: {"type": "model", "again": false}\n\n'  # never says which model
    assert response.text == start * 2 + 'data: {"type": "text", "text": "I can\'t."}\n\n'
    first, second = (c.request for c in gemini.calls)
    private = {"run_sql", "show_chart", "show_transaction", "code_execution"}
    assert offered(first).isdisjoint(private)
    assert json.loads(second.content)["input"][-1]["is_error"]


@pytest.mark.usefixtures("visitors_on")
@respx.mock
async def test_a_visitor_asking_about_money_gets_the_pin_button(client: httpx.AsyncClient) -> None:
    respx.post(URL).mock(side_effect=[reply(calls("ask_for_pin")), reply(says("It's private."))])
    assert '{"type": "pin"}' in (await ask_as_visitor(client)).text


@pytest.mark.usefixtures("visitors_on")
@respx.mock
async def test_visitors_share_a_daily_limit(client: httpx.AsyncClient) -> None:
    respx.post(URL).mock(return_value=reply(says("Hello.")))
    codes = [(await ask_as_visitor(client, ip)).status_code for ip in "abcd"]
    assert codes == [200, 200, 200, 429]


def test_one_visitor_cannot_use_up_the_day() -> None:
    count = VisitorCount()
    asked = [count.allow("a", 1000) for _ in range(VISITOR_REQUESTS_AN_HOUR + 1)]
    assert asked.count(True) == VISITOR_REQUESTS_AN_HOUR
    assert count.allow("b", 1000)


@pytest.mark.usefixtures("chat_on")
async def test_the_visitors_chat_is_off_by_default(client: httpx.AsyncClient) -> None:
    assert (await ask_as_visitor(client)).status_code == 503
