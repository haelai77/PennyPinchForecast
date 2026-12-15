"""POST /reveal: check the PIN that shows real amounts on the PennyPinch page.

The page starts with amounts hidden; turning that off asks for a PIN, checked here against
REVEAL_PIN in .env. It guards against someone glancing at a signed-in screen, not against the
signed-in user: the route sits behind Cloudflare Access like the rest of /api. Five wrong PINs in a
row lock it for five minutes, so the PIN can't be guessed by trying them all.
"""

import hmac
import time
from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Response

from app.core.config import Settings, get_settings
from app.schemas.reveal import RevealIn

router = APIRouter(tags=["Reveal"])

MAX_WRONG = 5
LOCKOUT_SECONDS = 300


@dataclass
class WrongPins:
    """Wrong PINs in a row, and when the lock (if any) ends."""

    count: int = 0
    locked_until: float = 0.0


@lru_cache
def get_wrong_pins() -> WrongPins:
    """The app's one wrong-PIN counter (a dependency, so tests can start from zero)."""
    return WrongPins()


@router.post("/reveal", status_code=204)
async def reveal(
    body: Annotated[RevealIn, Form()],
    settings: Annotated[Settings, Depends(get_settings)],
    wrong: Annotated[WrongPins, Depends(get_wrong_pins)],
) -> Response:
    """204 if the PIN is right; 403 if wrong; 429 while locked; 503 if no PIN is set.

    A form, not JSON: browsers ask permission (an OPTIONS request) before sending JSON to another
    origin, and Cloudflare Access refuses that request because it carries no login.

    Async with no awaits, so each check-and-count runs whole on the event loop: parallel
    guesses can't all slip past the lock before it's set (as they could in a thread pool)."""
    pin = settings.reveal_pin.get_secret_value()
    if not pin:
        raise HTTPException(503, "No PIN is set, so amounts can't be shown.")
    if time.monotonic() < wrong.locked_until:
        raise HTTPException(429, "Too many wrong PINs. Try again in a few minutes.")
    if not hmac.compare_digest(body.pin.encode(), pin.encode()):
        wrong.count += 1
        if wrong.count >= MAX_WRONG:
            wrong.count = 0
            wrong.locked_until = time.monotonic() + LOCKOUT_SECONDS
        raise HTTPException(403, "Wrong PIN.")
    wrong.count = 0
    return Response(status_code=204)
