"""Errors raised by the Trading 212 client, so callers never handle raw httpx exceptions."""


class Trading212Error(Exception):
    """Base class for Trading 212 failures."""


class Trading212Unavailable(Trading212Error):
    """Unreachable, a server error, a timeout or rate limited. Retrying later may work."""


class Trading212Rejected(Trading212Error):
    """Refused (4xx): wrong API key or secret (401), or a permission missing from the key (403)."""

    def __init__(self, status_code: int) -> None:
        """Keep the status code and explain the likely cause in the message."""
        self.status_code = status_code
        reason = {401: "wrong API key or secret", 403: "a permission is missing from the API key"}
        super().__init__(f"Trading 212 refused the request: {reason.get(status_code, status_code)}")
