from secrets import compare_digest, token_urlsafe
from time import monotonic
from typing import Annotated
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from app.app_settings import Settings, get_settings
from app.integrations.truelayer import exchange_code

router = APIRouter(prefix="/connections", tags=["Connections"])


@router.get("/truelayer/start")
def start_connection(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> RedirectResponse:
    """Start bank authorisation and remember the attempt for ten minutes (600 seconds for users to finish connecting to bank)."""
    if not settings.truelayer_client_id.strip():
        raise HTTPException(
            status_code=503,
            detail="Set TRUELAYER_CLIENT_ID in your .env before connecting a bank.",
        )

    state = token_urlsafe(32) #32 random bytes for checks against substitution attacks 

    # Remember active attempts server-side, so a callback can only be used once.
    attempts = request.app.state.truelayer_oauth_attempts
    now = monotonic()
    for old_state, deadline in list(attempts.items()):
        if deadline <= now:
            del attempts[old_state]
    attempts[state] = now + 600

    query = urlencode( # encodes dict into query param string
        {
            "response_type": "code",
            "client_id": settings.truelayer_client_id,
            "redirect_uri": settings.truelayer_redirect_uri,
            "scope": "accounts balance transactions offline_access",
            "state": state,
        }
    )

    response = RedirectResponse(
        url=f"https://auth.truelayer.com/?{query}", status_code=302
    )

    # The callback must compare this cookie with the returned state, then clear it.
    response.set_cookie(
        key="truelayer_oauth_state",
        value=state, # compared with the state returned by true layer
        max_age=600,
        path="/connections/truelayer",
        httponly=True,
        secure=request.url.scheme == "https",
        samesite="lax",
    )

    response.headers["Cache-Control"] = "no-store" # tell browser to not cache the redirect
    response.headers["Referrer-Policy"] = "no-referrer" # do not forwards this endpoint address as referer
    return response


def callback_result(message: str, status_code: int) -> JSONResponse:
    """Return a non-cacheable result and clear the OAuth state cookie."""
    response = JSONResponse({"message": message}, status_code=status_code)
    response.delete_cookie("truelayer_oauth_state", path="/connections/truelayer")
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


@router.get("/truelayer/callback")
async def truelayer_callback(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> JSONResponse:
    """Validate the connection attempt and store exchanged tokens in memory."""
    expected = request.cookies.get("truelayer_oauth_state")
    if not state or not expected or not compare_digest(state.encode(), expected.encode()):
        return callback_result("Invalid connection state. Start a new connection.", 400)
    # Consume before the network call to prevent replay or concurrent reuse.
    deadline = request.app.state.truelayer_oauth_attempts.pop(state, None)
    if deadline is None or deadline <= monotonic():
        return callback_result("Connection attempt expired or already used. Start again.", 400)
    if error:
        return callback_result("Bank authorisation was cancelled or denied. Start again.", 400)
    if not code:
        return callback_result("TrueLayer did not return an authorisation code.", 400)
    if not settings.truelayer_client_secret.get_secret_value().strip():
        return callback_result("Set TRUELAYER_CLIENT_SECRET in .env, then start again.", 503)
    try:
        tokens = await exchange_code(code, settings)
    except httpx.HTTPStatusError:
        return callback_result("TrueLayer rejected the exchange. Check Live settings and reconnect.", 502)
    except httpx.RequestError:
        return callback_result("Could not reach TrueLayer. Start a new connection and retry.", 502)
    except ValueError:
        return callback_result("TrueLayer returned an unexpected token response. Reconnect.", 502)
    # Temporary single-user storage. Restarting the server clears these tokens.
    request.app.state.truelayer_tokens = tokens
    return callback_result("Bank connected. Tokens are stored in backend memory until restart.", 200)
