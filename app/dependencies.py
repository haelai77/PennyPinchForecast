"""Shared objects the app creates once at startup, and the FastAPI dependencies that hand them out.

The lifespan in main.py stores them on `app.state`; endpoints ask for them with `Depends`, so tests
can swap them through `app.dependency_overrides`.
"""

from typing import Annotated

import httpx
from fastapi import Depends, Request

from app.core.config import Settings, get_settings
from app.integrations.gemini import GeminiClient
from app.integrations.trading212 import Trading212Client
from app.integrations.truelayer import TrueLayerAuthClient

# Applies to every outgoing request made with the shared client.
HTTP_TIMEOUT_SECONDS = 15.0


def new_http_client() -> httpx.AsyncClient:
    """The app's one outgoing HTTP client (connection pool). Close it at shutdown."""
    return httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS)


def build_truelayer_auth(http: httpx.AsyncClient, settings: Settings) -> TrueLayerAuthClient:
    """The TrueLayer auth client for the app's credentials in `settings`."""
    return TrueLayerAuthClient(
        http,
        client_id=settings.truelayer_client_id,
        client_secret=settings.truelayer_client_secret.get_secret_value(),
        redirect_uri=settings.truelayer_redirect_uri,
    )


def get_http_client(request: Request) -> httpx.AsyncClient:
    """The shared outgoing HTTP client created by the lifespan."""
    return request.app.state.http


def get_truelayer_auth(request: Request) -> TrueLayerAuthClient:
    """The TrueLayer auth client created by the lifespan."""
    return request.app.state.truelayer_auth


def get_trading212_client(
    http: Annotated[httpx.AsyncClient, Depends(get_http_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> Trading212Client | None:
    """A Trading 212 client if an API key is configured, else None (Trading 212 isn't synced)."""
    secret = settings.trading212_api_secret.get_secret_value()
    if not settings.trading212_api_key or not secret:
        return None
    return Trading212Client(http, settings.trading212_api_key, secret, settings.trading212_base_url)


def get_gemini_client(
    http: Annotated[httpx.AsyncClient, Depends(get_http_client)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> GeminiClient | None:
    """A Gemini client if an API key is configured, else None (the chat is off)."""
    key = settings.gemini_api_key.get_secret_value()
    return GeminiClient(http, key, settings.gemini_models) if key else None
