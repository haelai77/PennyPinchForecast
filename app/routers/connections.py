from secrets import token_urlsafe
from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse

from app.app_settings import Settings, get_settings

router = APIRouter(prefix="/connections", tags=["Connections"])


@router.get("/truelayer/start")
def start_connection(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> RedirectResponse:
    """Start bank authorisation. Callback handling is added separately."""
    if not settings.truelayer_client_id.strip():
        raise HTTPException(
            status_code=503,
            detail="Set TRUELAYER_CLIENT_ID in your .env before connecting a bank.",
        )

    state = token_urlsafe(32) #32 random bytes for checks against substitution attacks 

    query = urlencode( # encodes dict into query string 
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
