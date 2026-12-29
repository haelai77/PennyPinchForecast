"""Whether this browser is logged in, and the way back to the site after logging in or out.

GET /session and GET /login sit behind Access like the rest of /api, so reaching one means the login
already happened. The site's login chip links to /login with `next` set to the page to return to.
After a logout, Access only sends the browser to an address on a domain it guards, so that goes
through GET /public/return here.
"""

from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import RedirectResponse

from app.core.config import Settings, get_settings

router = APIRouter(tags=["Session"])
public_router = APIRouter(tags=["Public"])


@router.get("/session", status_code=204)
def session() -> Response:
    """204 if this browser is logged in; Access answers for it if not."""
    return Response(status_code=204)


@router.get("/login")
@public_router.get("/return")
def back_to_site(
    settings: Annotated[Settings, Depends(get_settings)], next: str | None = None
) -> RedirectResponse:
    """Redirect to `next`, or the first frontend origin. Only frontend pages are allowed, so
    the route can't be used to send someone to another site (an open redirect)."""
    target = next or settings.frontend_origins[0]
    if not _on_frontend(target, settings.frontend_origins):
        raise HTTPException(400, "next must be a page on the frontend.")
    return RedirectResponse(target, status_code=303)


def _on_frontend(url: str, origins: list[str]) -> bool:
    """Whether `url` is on one of the frontend origins (scheme and host must match exactly)."""
    try:
        parts = urlsplit(url)
    except ValueError:  # not an address at all, such as "http://["
        return False
    return f"{parts.scheme}://{parts.netloc}" in origins
