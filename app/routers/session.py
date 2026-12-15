"""GET /login: send the browser back to the frontend once Cloudflare Access has signed it in.

The route sits behind Access like the rest of /api, so reaching it means the login already
happened. The frontend's "Log in" button links here with `next` set to the page to return to.
"""

from typing import Annotated
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse

from app.core.config import Settings, get_settings

router = APIRouter(tags=["Session"])


@router.get("/login")
def login(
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
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}" in origins
