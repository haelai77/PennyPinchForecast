"""POST /chat: ask the AI and stream its answer. One for the owner, one for visitors.

The answer is a stream of events (text, queries run, charts, page actions, errors), one JSON object
each. Server-sent events rather than plain lines: Cloudflare's tunnel passes those on at once.

Both take a form for the reason given in reveal.py.
"""

import json
from collections import Counter
from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends, Form, Header, HTTPException
from fastapi.responses import StreamingResponse

from app.core.config import Settings, get_settings
from app.dependencies import get_gemini_client
from app.integrations.gemini import GeminiClient
from app.schemas.chat import ChatIn
from app.services.chat import answer

router = APIRouter(tags=["Chat"])
public_router = APIRouter(tags=["Public"])

VISITOR_REQUESTS_AN_HOUR = 40  # each; a question that presses things takes several
MAX_VISITOR_CHARS = 300_000  # ten looks at a page and the site's text fit well inside


@dataclass
class VisitorCount:
    """Requests visitors have made this hour (each) and today (all of them)."""

    hour: str = ""
    by_visitor: Counter[str] = field(default_factory=Counter)
    day: str = ""
    total: int = 0

    def allow(self, visitor: str, a_day: int) -> bool:
        """Count one more request, unless it goes over a limit."""
        now = datetime.now(UTC)
        if self.hour != (hour := f"{now:%Y-%m-%d %H}"):
            self.hour, self.by_visitor = hour, Counter()
        if self.day != (day := f"{now:%Y-%m-%d}"):
            self.day, self.total = day, 0
        if self.total >= a_day or self.by_visitor[visitor] >= VISITOR_REQUESTS_AN_HOUR:
            return False
        self.by_visitor[visitor] += 1
        self.total += 1
        return True


@lru_cache
def get_visitor_count() -> VisitorCount:
    """The app's one visitor counter (a dependency, so tests can start from zero)."""
    return VisitorCount()


@router.post("/chat")
async def chat(
    asked: Annotated[ChatIn, Form()],
    settings: Annotated[Settings, Depends(get_settings)],
    gemini: Annotated[GeminiClient | None, Depends(get_gemini_client)],
) -> StreamingResponse:
    """Answer the owner, with their data; 503 if the chat isn't set up."""
    analyst_url = settings.analyst_database_url.get_secret_value()
    if gemini is None or not analyst_url:
        raise HTTPException(503, "The chat isn't set up: see GEMINI_API_KEY in .env.example.")
    return _stream(gemini, analyst_url, asked)


@public_router.post("/chat")
async def visitor_chat(
    asked: Annotated[ChatIn, Form()],
    settings: Annotated[Settings, Depends(get_settings)],
    gemini: Annotated[GeminiClient | None, Depends(get_gemini_client)],
    count: Annotated[VisitorCount, Depends(get_visitor_count)],
    visitor: Annotated[str, Header(alias="CF-Connecting-IP")] = "",  # set by Cloudflare
) -> StreamingResponse:
    """Answer anyone, about the site and not the data; 503 if it's off, 429 over the limits."""
    if gemini is None or not settings.visitor_requests_a_day:
        raise HTTPException(503, "The chat is off for visitors: see .env.example.")
    if len(asked.model_dump_json()) > MAX_VISITOR_CHARS:
        raise HTTPException(413, "That's too long.")
    if not count.allow(visitor, settings.visitor_requests_a_day):
        raise HTTPException(429, "Too many questions. Try again later.")
    return _stream(gemini, None, asked)


def _stream(gemini: GeminiClient, analyst_url: str | None, asked: ChatIn) -> StreamingResponse:
    """The answer, each part a server-sent event."""

    async def events() -> AsyncGenerator[str]:
        """Each part as `data: {...}`."""
        async for part in answer(gemini, analyst_url, asked):
            yield f"data: {json.dumps(part)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream")
