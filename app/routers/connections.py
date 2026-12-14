"""Bank connection endpoints: start authorisation and receive TrueLayer's callback.

The router handles HTTP only (state cookie, responses); the work happens in services.
"""

from enum import StrEnum
from secrets import compare_digest, token_urlsafe
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_session
from app.dependencies import get_http_client, get_truelayer_auth
from app.integrations.truelayer import (
    TrueLayerAuthClient,
    TrueLayerBadResponse,
    TrueLayerRejected,
    TrueLayerUnavailable,
)
from app.repositories import oauth_attempts as oauth_attempts_repo
from app.services.connections import complete_connection
from app.services.sync import SyncStatus

router = APIRouter(prefix="/connections", tags=["Connections"])

CALLBACK_PATH = "/api/connections/truelayer/callback"  # full path: the app mounts this under /api
STATE_COOKIE = "truelayer_oauth_state"
STATE_COOKIE_PATH = "/api/connections/truelayer"  # sent to /start and /callback only


class SupportedBank(StrEnum):
    """The banks this app connects to, by TrueLayer provider ID."""

    FIRST_DIRECT = "ob-first-direct"
    CHASE = "ob-chase"  # works, but isn't listed in TrueLayer's bank picker


@router.get("/truelayer/start")
async def start_connection(
    auth: Annotated[TrueLayerAuthClient, Depends(get_truelayer_auth)],
    session: Annotated[AsyncSession, Depends(get_session)],
    bank: SupportedBank,
) -> RedirectResponse:
    """Send the user to the chosen bank's TrueLayer consent page. They have ten minutes to finish.

    The bank picker is skipped. Chase only approves in its mobile app, so start Chase on a phone.
    """
    _require_credentials(auth)

    state = token_urlsafe(32)  # 32 random bytes, checks against substitution attacks
    await oauth_attempts_repo.create_oauth_attempt(session, state)
    await session.commit()

    response = RedirectResponse(url=auth.authorize_url(state, bank), status_code=302)
    # The callback compares this cookie with the state TrueLayer returns, then clears it.
    response.set_cookie(
        key=STATE_COOKIE,
        value=state,
        max_age=int(oauth_attempts_repo.OAUTH_ATTEMPT_TTL.total_seconds()),
        path=STATE_COOKIE_PATH,
        httponly=True,
        # From config rather than the request, which may look like http behind a proxy.
        secure=auth.redirect_uri.startswith("https://"),
        samesite="lax",
    )
    _no_cache(response)
    return response


@router.get("/truelayer/callback")
async def truelayer_callback(
    request: Request,
    auth: Annotated[TrueLayerAuthClient, Depends(get_truelayer_auth)],
    http: Annotated[httpx.AsyncClient, Depends(get_http_client)],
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
    if not auth.has_client_secret:
        return _callback_result("Set TRUELAYER_CLIENT_SECRET in .env, then start again.", 503)

    try:
        connected = await complete_connection(session, code, auth, http)
    except TrueLayerRejected:
        return _callback_result(
            "TrueLayer rejected the exchange. Check settings and reconnect.", 502
        )
    except TrueLayerUnavailable:
        return _callback_result("Could not reach TrueLayer. Start a new connection and retry.", 502)
    except TrueLayerBadResponse:
        return _callback_result("TrueLayer returned an unexpected response. Reconnect.", 502)
    first = connected.first_sync
    if first.status != SyncStatus.SYNCED:
        return _callback_result(
            f"Connected {connected.label}, but importing its history failed ({first.status}). "
            "POST /sync to retry with the last 90 days.",
            200,
        )
    return _callback_result(
        f"Connected {connected.label}. Imported {first.transactions} transactions "
        f"from {first.accounts} accounts.",
        200,
    )


def _require_credentials(auth: TrueLayerAuthClient) -> None:
    """Fail before the user goes to their bank, not after the code has been used.

    The encryption key needs no check here: startup fails without a valid one.
    """
    if not auth.client_id.strip():
        raise HTTPException(503, "Set TRUELAYER_CLIENT_ID in your .env before connecting a bank.")
    if not auth.has_client_secret:
        raise HTTPException(
            503, "Set TRUELAYER_CLIENT_SECRET in your .env before connecting a bank."
        )


def _callback_result(message: str, status_code: int) -> JSONResponse:
    """A non-cacheable result that also clears the state cookie."""
    response = JSONResponse({"message": message}, status_code=status_code)
    response.delete_cookie(STATE_COOKIE, path=STATE_COOKIE_PATH)
    _no_cache(response)
    return response


def _no_cache(response: JSONResponse | RedirectResponse) -> None:
    """Stop browsers caching the response or sending its URL on as a referer."""
    response.headers["Cache-Control"] = "no-store"  # don't cache redirects or results
    response.headers["Referrer-Policy"] = "no-referrer"  # don't forward these URLs as referer
