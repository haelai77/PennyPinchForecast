"""Errors raised by the TrueLayer client, so callers never handle raw httpx exceptions."""


class TrueLayerError(Exception):
    """Base class for TrueLayer failures."""


class TrueLayerUnavailable(TrueLayerError):
    """TrueLayer could not be reached or had a server error. Retrying later may work."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        """Keep the HTTP status, if there was a response at all."""
        self.status_code = status_code  # None when TrueLayer could not be reached at all
        super().__init__(message)


class TrueLayerRejected(TrueLayerError):
    """TrueLayer refused the request (HTTP 4xx), e.g. an invalid or expired code or token."""

    def __init__(self, status_code: int, error: str | None = None) -> None:
        """Keep the HTTP status and OAuth error code, which show whether to reconnect."""
        self.status_code = status_code
        self.error = error  # OAuth error code such as "invalid_grant", when provided
        super().__init__(f"TrueLayer rejected the request: HTTP {status_code}, error={error}")


class TrueLayerBadResponse(TrueLayerError):
    """TrueLayer answered successfully but not in the shape this app expects."""
