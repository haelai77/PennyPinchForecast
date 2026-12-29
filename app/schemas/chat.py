"""What POST /chat takes: the question, the conversation so far and what the page shows."""

from pydantic import BaseModel, Field, Json


class PastTurn(BaseModel):
    """An earlier question, the text of its answer and the queries behind it."""

    question: str
    answer: str
    sql: list[str] = []


class PageResult(BaseModel):
    """What came of something the AI asked the browser to do."""

    call_id: str
    name: str
    result: str
    failed: bool


class ChatIn(BaseModel):
    """A form, so the lists and `page` arrive as JSON text.

    `steps` and `results` carry on a question that paused for the browser: the steps the server sent
    with its `act` event, and what the browser did about them."""

    question: str = Field(min_length=1, max_length=2000)
    history: Json[list[PastTurn]] = []
    page: Json[dict] = {}  # the open page, the list of pages and any read before, for the AI
    steps: Json[list[dict]] = []
    results: Json[list[PageResult]] = []
