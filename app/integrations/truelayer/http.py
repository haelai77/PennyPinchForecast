"""Shared HTTP settings for TrueLayer calls."""

import httpx

REQUEST_TIMEOUT_SECONDS = 15.0


def new_client() -> httpx.AsyncClient:
    """An HTTP client with this integration's timeout. Use with `async with`."""
    return httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS)
