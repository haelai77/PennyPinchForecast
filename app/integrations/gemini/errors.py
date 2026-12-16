"""Errors raised by the Gemini client, so callers never handle raw httpx exceptions."""


class GeminiError(Exception):
    """Gemini refused the request or broke off part-way. The message is safe to show."""


class GeminiBusy(GeminiError):
    """Out of free requests (429) or overloaded (5xx): another model may still answer."""

    def __init__(self, message: str, for_today: bool = False) -> None:
        """`for_today`: the day's requests are used up, not just the minute's."""
        super().__init__(message)
        self.for_today = for_today
