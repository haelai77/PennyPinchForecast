"""The AI chat: sends a question to Gemini, runs the tools it asks for, and streams the answer.

Gemini never touches the database or the page. It asks for a tool, this runs it and sends the result
back, and so on until it answers. SQL runs with the read-only analyst login; page tools only send
the browser an instruction; Python runs on Google's machines.

Visitors get the same loop without that login: a guide to the site with no data tools.

A question comes with the open page's words and a list of the others, which the AI can ask to read.

Reading, clicking and typing need an answer from the browser. For those the stream ends with an
`act` event holding the calls and the steps so far; the browser does them and asks again with the
results.
"""

import json
from collections import Counter
from collections.abc import AsyncGenerator
from datetime import date
from typing import Any

from app.integrations.gemini import (
    CodePiece,
    GeminiClient,
    GeminiError,
    ImagePiece,
    ModelPiece,
    Reply,
    TextPiece,
)
from app.repositories.analysis import QueryError, QueryResult, run_query
from app.schemas.chat import ChatIn
from app.services.chat_prompts import GUIDE, OWNER

MAX_REPLIES = 8  # model requests for one question, so it can't loop through the daily allowance
MAX_VISITOR_REPLIES = 3  # the same for a visitor, whose tools need no more
MAX_ACTIONS = 10  # looks, clicks and the like on the page for one question
MAX_READS = 3  # times it can ask for other pages' words, any number at once
HISTORY_TURNS = 10

type Part = dict[str, Any]  # one piece of the answer, as the page receives it


def _tool(name: str, description: str, **properties: Any) -> dict[str, Any]:
    """A tool declaration whose every argument is required."""
    parameters = {"type": "object", "properties": properties, "required": list(properties)}
    return {
        "type": "function",
        "name": name,
        "description": description,
        "parameters": parameters,
    }


_SQL = {"type": "string", "description": "One PostgreSQL SELECT over the tables described."}
_DAY = {"type": "string", "description": "YYYY-MM-DD"}

_OPEN_PAGE = _tool(
    "open_page",
    "Go to another page of the site.",
    path={"type": "string", "description": "A path from `pages`, e.g. /cv"},
)

OWNER_TOOLS = [
    _tool("run_sql", "Query the database. Returns at most 1,000 rows.", sql=_SQL),
    _tool(
        "show_chart",
        "Query the database and draw the rows as a chart in the chat. Also returns the rows.",
        sql=_SQL,
        kind={"type": "string", "enum": ["bar", "line"]},
        title={"type": "string", "description": "Short, with the unit, e.g. Spending by month (£)"},
        x={"type": "string", "description": "Column for the x axis; format dates as short text."},
        y={"type": "string", "description": "Numeric column to plot."},
    ),
    _OPEN_PAGE,
    _tool(
        "show_dates",
        "Move PennyPinch's balance chart to these dates. It covers a year back and 30 days ahead.",
        start=_DAY,
        end=_DAY,
    ),
    _tool(
        "show_transaction",
        "Turn PennyPinch's transaction list to this transaction and highlight it.",
        id={"type": "integer", "description": "id from transactions or trades."},
    ),
    {"type": "code_execution"},
]

GUIDE_TOOLS = [
    _OPEN_PAGE,
    _tool("ask_for_pin", "Show Leo, and only Leo, the way to the bank data."),
]

_NUMBER = {"type": "integer", "description": "The control's number, from the latest look."}

# These are done by the browser, which sends back what happened.
READ_PAGES = _tool(
    "read_pages",
    "Get the words of other pages of the site, out of sight. Ask for every page you need at once.",
    paths={
        "type": "array",
        "items": {"type": "string"},
        "description": 'Paths from `pages`, e.g. ["/cv", "/projects/pennypinch"]',
    },
)
ACTION_TOOLS = [
    _tool(
        "scroll_to",
        "Scroll to anything on any page, opening that page first if needed.",
        path={"type": "string", "description": "The page's path, e.g. /cv"},
        to={
            "type": "string",
            "description": "One line copied exactly from that page's text: the heading of the part"
            " wanted, or the thing itself. Or just: up, down, top or bottom.",
        },
    ),
    _tool("look_at_page", "See the open page's controls, numbered, with the text around them."),
    _tool("click", "Press a button, link or other control on the open page.", number=_NUMBER),
    _tool(
        "type_text",
        "Replace what's in a text box and press Enter, or set a slider to a number.",
        number=_NUMBER,
        text={"type": "string"},
    ),
    _tool(
        "choose",
        "Pick an option in a drop-down.",
        number=_NUMBER,
        option={"type": "string", "description": "The option's exact text."},
    ),
]
ACTION_NAMES = {tool["name"] for tool in ACTION_TOOLS}


async def answer(
    gemini: GeminiClient, analyst_url: str | None, asked: ChatIn
) -> AsyncGenerator[Part]:
    """Answer one question, yielding the parts of the answer as they come.

    `analyst_url` is the login for the owner's data. None means a visitor is asking."""
    if analyst_url:
        instructions, tools, max_replies = OWNER, OWNER_TOOLS, MAX_REPLIES
    else:
        instructions, tools, max_replies = GUIDE, GUIDE_TOOLS, MAX_VISITOR_REPLIES
    conversation = _conversation(asked)
    steps = asked.steps + [
        _result(r.name, r.call_id, r.result, failed=r.failed) for r in asked.results
    ]
    browser_tools = _browser_tools(asked)
    browser_names = {tool["name"] for tool in browser_tools}
    tools = tools + browser_tools
    try:
        for _ in range(max_replies):
            calls: list[dict[str, Any]] = []
            async for piece in gemini.reply(instructions, conversation + steps, tools):
                match piece:
                    case ModelPiece(model, again):
                        name = {"model": model} if analyst_url else {}  # for the owner only
                        yield {"type": "model", "again": again, **name}
                    case TextPiece(text):
                        yield {"type": "text", "text": text}
                    case CodePiece(code):
                        yield {"type": "code", "code": code}
                    case ImagePiece(mime_type, data):
                        yield {"type": "image", "mime_type": mime_type, "data": data}
                    case Reply(new_steps):
                        steps += new_steps
                        calls = [s for s in new_steps if _is_call(s)]
            if not calls:
                return
            for_browser = [c for c in calls if c["name"] in browser_names]
            for call in calls:
                if call in for_browser:
                    continue
                if analyst_url:
                    parts, result, failed = await _run_tool(analyst_url, call)
                else:
                    parts, result, failed = _run_guide_tool(call)
                for part in parts:
                    yield part
                steps.append(_result(call["name"], call["id"], json.dumps(result), failed=failed))
            if for_browser:
                yield {"type": "act", "calls": for_browser, "steps": steps}
                return
        yield {"type": "error", "message": "That took too many steps. Try a narrower question."}
    except GeminiError as exc:
        yield {"type": "error", "message": str(exc)}


def _browser_tools(asked: ChatIn) -> list[dict[str, Any]]:
    """What the browser can still be asked to do for this question."""
    done = Counter(step["name"] for step in asked.steps if _is_call(step))
    tools = []
    if "read" in asked.page and done["read_pages"] < MAX_READS:
        tools.append(READ_PAGES)
    if sum(done[name] for name in ACTION_NAMES) < MAX_ACTIONS:
        tools += ACTION_TOOLS
    return tools


def _is_call(step: dict[str, Any]) -> bool:
    """Whether a step is the model asking for one of our tools."""
    return step["type"] == "function_call"


def _result(name: str, call_id: str, text: str, *, failed: bool) -> dict[str, Any]:
    """What a tool gave back, as a step."""
    return {
        "type": "function_result",
        "name": name,
        "call_id": call_id,
        "is_error": failed,
        "result": [{"type": "text", "text": text}],
    }


def _conversation(asked: ChatIn) -> list[dict[str, Any]]:
    """The earlier turns, then the question with today's date and what the site shows."""
    steps = []
    past = asked.history[-HISTORY_TURNS:]
    for turn in past:
        steps.append(_said("user_input", turn.question))
        if turn.answer:
            steps.append(_said("model_output", turn.answer))
    site = json.dumps(_site(asked.page), ensure_ascii=False)
    now = f"Today is {date.today():%A %d %B %Y}. The site: {site}"
    queries = [t.model_dump(include={"question", "sql"}) for t in past if t.sql]
    if queries:
        now += f" The queries behind your earlier answers: {json.dumps(queries)}"
    return [*steps, _said("user_input", f"{asked.question}\n\n[{now}]")]


def _site(page: dict[str, Any]) -> dict[str, Any]:
    """What the site shows. A copy of the site from before read_pages sends every page's words in
    one list, so those are sorted into the open page and the ones already read."""
    if "read" in page or "pages" not in page:
        return page
    pages = page["pages"]
    return {
        "open": next((p for p in pages if p.get("open")), None),
        "read": [p for p in pages if not p.get("open")],
    }


def _said(who: str, text: str) -> dict[str, Any]:
    """One side of a past turn, as a step."""
    return {"type": who, "content": [{"type": "text", "text": text}]}


async def _run_tool(analyst_url: str, call: dict[str, Any]) -> tuple[list[Part], Any, bool]:
    """Run one tool: the parts the page should get, what to tell the AI, and whether it failed."""
    try:
        match call["name"], call["arguments"]:
            case "run_sql", {"sql": sql}:
                return [_query(sql)], _as_json(await run_query(analyst_url, sql)), False
            case "show_chart", {"sql": sql, "kind": "bar" | "line" as kind, "title": title} as args:
                result = await run_query(analyst_url, sql)
                chart = {"type": "chart", "kind": kind, "title": title}
                points = _points(result, args.get("x"), args.get("y"))
                return [_query(sql), chart | {"points": points}], _as_json(result), False
            case "open_page", {"path": str(path)}:
                return [{"type": "page", "show": "page", "path": path}], f"Opened {path}.", False
            case "show_dates", {"start": start, "end": end}:
                first, last = date.fromisoformat(start), date.fromisoformat(end)
                dates = {"from": first.isoformat(), "to": last.isoformat()}
                return [{"type": "page", "show": "dates", **dates}], "Shown.", False
            case "show_transaction", {"id": int(wanted)}:
                position = await _position(analyst_url, wanted)
                place = {"id": wanted, "position": position}
                return [{"type": "page", "show": "transaction", **place}], "Shown.", False
    except (QueryError, ValueError) as exc:
        return [], str(exc), True
    return [], "There is no such tool, or its arguments are wrong.", True


def _run_guide_tool(call: dict[str, Any]) -> tuple[list[Part], Any, bool]:
    """The same for a visitor. Has no login, so no tool call can reach the owner's data."""
    match call["name"], call["arguments"]:
        case "open_page", {"path": str(path)}:
            return [{"type": "page", "show": "page", "path": path}], f"Opened {path}.", False
        case "ask_for_pin", _:
            return [{"type": "pin"}], "The way in is under your answer. Say it's private.", False
    return [], "There is no such tool, or its arguments are wrong.", True


def _query(sql: str) -> Part:
    """A query the AI ran, so the page can show its working."""
    return {"type": "query", "sql": sql}


def _as_json(result: QueryResult) -> dict[str, Any]:
    """A query's rows for the AI, saying if some were left out."""
    note = (
        {"note": "Only the first 1,000 rows. Aggregate, or tell the owner."} if result.cut else {}
    )
    return {"columns": result.columns, "rows": result.rows, **note}


def _points(result: QueryResult, x: str | None, y: str | None) -> list[dict[str, Any]]:
    """The chart's points from two of the query's columns; ValueError if they don't fit."""
    if x not in result.columns or y not in result.columns:
        raise ValueError(f"x and y must be columns of the query: {', '.join(result.columns)}.")
    xi, yi = result.columns.index(x), result.columns.index(y)
    if not all(isinstance(row[yi], int | float | None) for row in result.rows):
        raise ValueError(f"{y} must be a number.")
    midnight = "T00:00:00+00:00"  # a whole day or month: just the date reads better
    return [{"x": str(row[xi]).removesuffix(midnight), "y": row[yi]} for row in result.rows]


async def _position(analyst_url: str, wanted: int) -> int:
    """How many transactions come before this one in the page's newest-first list."""
    result = await run_query(
        analyst_url,
        "WITH list AS (SELECT id, booked_at FROM transactions"
        " UNION ALL SELECT id, booked_at FROM trades)"
        " SELECT count(newer.id) FROM list AS it LEFT JOIN list AS newer"
        " ON (newer.booked_at, newer.id) > (it.booked_at, it.id)"
        f" WHERE it.id = {wanted} GROUP BY it.id",
    )
    if not result.rows:
        raise ValueError("No transaction has that id.")
    return result.rows[0][0]
