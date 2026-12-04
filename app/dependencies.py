"""Shared objects the app creates once at startup, and the FastAPI dependencies that hand them out.

The lifespan in main.py stores them on `app.state`; endpoints ask for them with `Depends`, so tests
can swap them through `app.dependency_overrides`.
"""

import httpx
from fastapi import Request

from app.core.config import Settings
from app.integrations.truelayer import TrueLayerAuthClient

# Applies to every outgoing request made with the shared client.
HTTP_TIMEOUT_SECONDS = 15.0


def new_http_client() -> httpx.AsyncClient:
    """The app's one outgoing HTTP client (connection pool). Close it at shutdown."""
    return httpx.AsyncClient(timeout=HTTP_TIMEOUT_SECONDS)


def build_truelayer_auth(http: httpx.AsyncClient, settings: Settings) -> TrueLayerAuthClient:
    return TrueLayerAuthClient(
        http,
        client_id=settings.truelayer_client_id,
        client_secret=settings.truelayer_client_secret.get_secret_value(),
        redirect_uri=settings.truelayer_redirect_uri,
    )


def get_http_client(request: Request) -> httpx.AsyncClient:
    return request.app.state.http


def get_truelayer_auth(request: Request) -> TrueLayerAuthClient:
    return request.app.state.truelayer_auth
