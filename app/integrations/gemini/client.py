"""Calls to Gemini's Interactions API with streaming.

A conversation is a list of steps (questions, the model's thoughts and text, tool calls and their
results). Nothing is stored at Google (`store: false`), so every request sends the whole list, with
the model's own steps exactly as they arrived: they carry signatures Google checks.
"""

import asyncio
import json
import logging
import re
import time
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from app.integrations.gemini.errors import GeminiBusy, GeminiError

URL = "https://generativelanguage.googleapis.com/v1beta/interactions?alt=sse"
API_REVISION = "2026-05-20"
TIMEOUT = httpx.Timeout(15, read=30)
# The best models come first and are often overloaded, when they refuse or queue a request. So each
# question goes down the list quickly, then back over the dependable ones more patiently. A model
# that was busy is left alone for a while, so each question doesn't wait for it.
BEST_MODELS = 3  # how many of the list are the busy ones
BEST_START_SECONDS, BEST_REST_SECONDS = 2, 600
START_SECONDS, REST_SECONDS = 4, 60
PATIENT_START_SECONDS = 25

logger = logging.getLogger(__name__)

_busy_until: dict[str, float] = {}  # by model, in time.monotonic() seconds

Step = dict[str, Any]


@dataclass
class ModelPiece:
    """Which model is writing this reply; comes first. `again`: the one before it was cut off
    part-way, so this starts the reply over and the pieces so far don't count."""

    model: str
    again: bool = False


@dataclass
class TextPiece:
    """A few words of the answer, as they are written."""

    text: str


@dataclass
class CodePiece:
    """Python the model ran on Google's machines."""

    code: str


@dataclass
class ImagePiece:
    """A plot drawn by that Python, base64."""

    mime_type: str
    data: str


@dataclass
class Reply:
    """The finished reply: every step the model took, ready to send back next time."""

    steps: list[Step]


type Piece = ModelPiece | TextPiece | CodePiece | ImagePiece | Reply


class GeminiClient:
    """Asks the first of several models that isn't out of requests or overloaded."""

    def __init__(self, http: httpx.AsyncClient, api_key: str, models: list[str]) -> None:
        """Share the app's HTTP client; `models` are tried in order."""
        self._http = http
        self._headers = {"x-goog-api-key": api_key, "Api-Revision": API_REVISION}
        self._models = models

    async def reply(
        self, instructions: str, steps: list[Step], tools: list[Step]
    ) -> AsyncGenerator[Piece]:
        """Stream the model's next reply: its pieces as they come, then the whole reply."""
        body = {
            "system_instruction": instructions,
            "input": steps,
            "tools": tools,
            "store": False,
            "stream": True,
        }
        tries = self._tries()
        cut_off = False
        for i, (model, patience) in enumerate(tries):
            started = False
            try:
                async for piece in self._stream({"model": model, **body}, patience):
                    if not started:
                        logger.info("%s is answering", model)
                        yield ModelPiece(model, again=cut_off)
                    started = True
                    yield piece
                return
            except GeminiBusy as exc:
                logger.warning("%s: %s", model, exc)
                rest = BEST_REST_SECONDS if model in self._models[:BEST_MODELS] else REST_SECONDS
                if exc.for_today:
                    rest = _seconds_to_reset()
                _busy_until[model] = time.monotonic() + rest
                cut_off = cut_off or started
                if i == len(tries) - 1:
                    raise

    def _tries(self) -> list[tuple[str, float]]:
        """Which models to ask, in order, and how many seconds each gets to start."""
        best, rest = self._models[:BEST_MODELS], self._models[BEST_MODELS:]
        now = time.monotonic()
        quick = [(m, BEST_START_SECONDS) for m in best] + [(m, START_SECONDS) for m in rest]
        awake = [(m, seconds) for m, seconds in quick if _busy_until.get(m, 0) <= now]
        return awake + [(m, PATIENT_START_SECONDS) for m in rest or best[-1:]]

    async def _stream(self, body: dict[str, Any], patience: float) -> AsyncGenerator[Piece]:
        """Send one request and turn its events into pieces and the finished reply.

        GeminiBusy if the model hasn't started within `patience` seconds."""
        steps: dict[int, Step] = {}
        try:
            async with (
                asyncio.timeout(patience) as limit,
                self._http.stream(
                    "POST", URL, json=body, headers=self._headers, timeout=TIMEOUT
                ) as response,
            ):
                if not response.is_success:
                    raise _refusal(response.status_code, (await response.aread()).decode())
                async for line in response.aiter_lines():
                    if not line.startswith("data: {"):
                        continue
                    limit.reschedule(None)  # it has started
                    event = json.loads(line.removeprefix("data: "))
                    match event.get("event_type"):
                        case "step.start":
                            steps[event["index"]] = event["step"]
                        case "step.delta":
                            _add(steps[event["index"]], event["delta"])
                            if piece := _piece(event["delta"]):
                                yield piece
                        case "interaction.completed":
                            yield Reply([_finished(steps[i]) for i in sorted(steps)])
                            return
                        case "error":
                            raise GeminiBusy("Gemini stopped part-way. Try again.")
        except TimeoutError as exc:
            raise GeminiBusy("Gemini is overloaded. Try again in a minute.") from exc
        except httpx.RequestError as exc:
            raise GeminiBusy("Couldn't reach Gemini. Try again.") from exc
        except (KeyError, ValueError) as exc:  # not the JSON Google documents
            raise GeminiError("Gemini sent an answer PennyPinch can't read.") from exc
        raise GeminiBusy("Gemini stopped part-way. Try again.")


def _piece(delta: dict[str, Any]) -> Piece | None:
    """What a streamed piece shows on the page, or None for the model's own bookkeeping."""
    match delta:
        case {"type": "text", "text": text}:
            return TextPiece(text)
        case {"type": "code_execution_call", "arguments": {"code": code}}:
            return CodePiece(code)
        case {"type": "image", "mime_type": mime_type, "data": data}:
            return ImagePiece(mime_type, data)
    return None


def _add(step: Step, delta: dict[str, Any]) -> None:
    """Add one streamed piece to its step, giving the shape a non-streamed reply has."""
    match delta["type"]:
        case "text":
            content = step.setdefault("content", [])
            if content and content[-1]["type"] == "text":
                content[-1]["text"] += delta["text"]
            else:
                content.append({"type": "text", "text": delta["text"]})
        case "image":
            step.setdefault("content", []).append(delta)
        case "thought_signature":
            step["signature"] = delta["signature"]
        case "thought_summary":
            step.setdefault("summary", []).append(delta["content"])
        case "arguments_delta":
            step["arguments_json"] = step.get("arguments_json", "") + delta["arguments"]
        case _:  # Google's own tools send their fields whole
            step.update({k: v for k, v in delta.items() if k != "type"})


def _finished(step: Step) -> Step:
    """The step with its streamed arguments, if any, read from JSON."""
    if "arguments_json" in step:
        step["arguments"] = json.loads(step.pop("arguments_json"))
    return step


def _seconds_to_reset() -> float:
    """Until daily limits start again: midnight in California, 08:00 UTC (07:00 in summer)."""
    now = datetime.now(UTC)
    reset = now.replace(hour=8, minute=0, second=0, microsecond=0)
    return ((reset if now < reset else reset + timedelta(days=1)) - now).total_seconds()


def _refusal(status: int, body: str) -> GeminiError:
    """The error for a refused request. Google's own text isn't shown: it can quote the request."""
    if status == 429:
        for_today = re.search(r"per.?day|daily", body, re.IGNORECASE) is not None
        return GeminiBusy("Out of free Gemini requests for now. Try again later.", for_today)
    if status >= 500:
        return GeminiBusy("Gemini is overloaded. Try again in a minute.")
    if status in (401, 403):
        return GeminiError("Gemini refused the API key (GEMINI_API_KEY).")
    return GeminiError(f"Gemini refused the request (HTTP {status}).")
