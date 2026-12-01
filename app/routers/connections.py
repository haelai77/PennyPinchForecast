"""Bank connection endpoints: start authorisation and receive TrueLayer's callback.

The router handles HTTP only (state cookie, responses); the work happens in services.
"""

from secrets import compare_digest, token_urlsafe
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.crypto import fernet_for
from app.core.db import get_session
from app.integrations.truelayer import (
    TrueLayerBadResponse,
    TrueLayerRejected,
    TrueLayerUnavailable,
    build_authorize_url,
)
from app.repositories import oauth_attempts as oauth_attempts_repo
from app.services.connections import complete_connection

router = APIRouter(prefix="/connections", tags=["Connections"])

CALLBACK_PATH = "/connections/truelayer/callback"
STATE_COOKIE = "truelayer_oauth_state"
STATE_COOKIE_PATH = "/connections/truelayer"  # sent to /start and /callback only


# Starts the interaction with TrueLayer to obtain the user's bank connection.
@router.get("/truelayer/start")
async def start_connection(
    settings: Annotated[Settings, Depends(get_settings)],
    session: Annotated[AsyncSession, Depends(get_session)],
) -> RedirectResponse:
    """Send the user to TrueLayer to pick a bank. They have ten minutes to finish."""
    _require_connect_settings(settings)

    state = token_urlsafe(32)  # 32 random bytes, checks against substitution attacks
    await oauth_attempts_repo.create_oauth_attempt(session, state)
    await session.commit()

    response = RedirectResponse(url=build_authorize_url(state, settings), status_code=302)
    # The callback compares this cookie with the state TrueLayer returns, then clears it.
    response.set_cookie(
        key=STATE_COOKIE,
        value=state,
        max_age=int(oauth_attempts_repo.OAUTH_ATTEMPT_TTL.total_seconds()),
        path=STATE_COOKIE_PATH,
        httponly=True,
        # From config rather than the request, which may look like http behind a proxy.
        secure=settings.truelayer_redirect_uri.startswith("https://"),
        samesite="lax",
    )
    _no_cache(response)
    return response


@router.get("/truelayer/callback")
async def truelayer_callback(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    session: Annotated[AsyncSession, Depends(get_session)],
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> JSONResponse:
    """Check the attempt, then exchange the code and store the bank connection."""
    expected = request.cookies.get(STATE_COOKIE)
    if not state or not expected or not compare_digest(state.encode(), expected.encode()):
        return _callback_result("Invalid connection state. Start a new connection.", 400)

    consumed = await oauth_attempts_repo.consume_oauth_attempt(session, state)
    # Commit now so the attempt stays used even if anything below fails: no replays.
    await session.commit()
    if not consumed:
        return _callback_result("Connection attempt expired or already used. Start again.", 400)
    if error:
        return _callback_result("Bank authorisation was cancelled or denied. Start again.", 400)
    if not code:
        return _callback_result("TrueLayer did not return an authorisation code.", 400)
    if not settings.truelayer_client_secret.get_secret_value().strip():
        return _callback_result("Set TRUELAYER_CLIENT_SECRET in .env, then start again.", 503)

    try:
        connected = await complete_connection(session, code, settings)
    except TrueLayerRejected:
        return _callback_result(
            "TrueLayer rejected the exchange. Check settings and reconnect.", 502
        )
    except TrueLayerUnavailable:
        return _callback_result("Could not reach TrueLayer. Start a new connection and retry.", 502)
    except TrueLayerBadResponse:
        return _callback_result("TrueLayer returned an unexpected response. Reconnect.", 502)
    return _callback_result(f"Connected {connected.label}.", 200)


def _require_connect_settings(settings: Settings) -> None:
    """Fail before the user goes to their bank, not after the code has been used."""
    if not settings.truelayer_client_id.strip():
        raise HTTPException(503, "Set TRUELAYER_CLIENT_ID in your .env before connecting a bank.")
    if not settings.truelayer_client_secret.get_secret_value().strip():
        raise HTTPException(
            503, "Set TRUELAYER_CLIENT_SECRET in your .env before connecting a bank."
        )
    try:
        fernet_for(settings.token_encryption_key.get_secret_value())
    except ValueError as exc:
        raise HTTPException(503, "Set a valid TOKEN_ENCRYPTION_KEY in your .env.") from exc


def _callback_result(message: str, status_code: int) -> JSONResponse:
    """A non-cacheable result that also clears the state cookie."""
    response = JSONResponse({"message": message}, status_code=status_code)
    response.delete_cookie(STATE_COOKIE, path=STATE_COOKIE_PATH)
    _no_cache(response)
    return response


def _no_cache(response: JSONResponse | RedirectResponse) -> None:
    response.headers["Cache-Control"] = "no-store"  # don't cache redirects or results
    response.headers["Referrer-Policy"] = "no-referrer"  # don't forward these URLs as referer
