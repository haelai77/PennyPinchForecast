"""Cloudflare Access check: every protected request must carry a valid Access token (a JWT).

Cloudflare Access logs the user in before a request reaches the tunnel, then adds a token signed
by Cloudflare in the Cf-Access-Jwt-Assertion header. Checking it here too means a request that
skipped Cloudflare (a missing policy, an exposed port) is refused. The check is off only when
neither setting is configured, as in local development and tests.
"""

from collections.abc import Callable
from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Depends, Header, HTTPException

from app.core.config import Settings, get_settings

ALGORITHMS = ["RS256"]  # fixed here, never taken from the token's own header

KeyLookup = Callable[[str], object]  # token -> the public key that signed it


def get_key_lookup(settings: Annotated[Settings, Depends(get_settings)]) -> KeyLookup:
    """Find the public key that signed a token, from our team's published Cloudflare keys.

    A dependency, so tests can swap in their own key with app.dependency_overrides.
    """
    team = settings.cf_access_team_domain

    def find_key(token: str) -> object:
        """The team key whose `kid` matches the token's header."""
        return _key_set(team).get_signing_key_from_jwt(token).key

    return find_key


def require_access(
    settings: Annotated[Settings, Depends(get_settings)],
    find_key: Annotated[KeyLookup, Depends(get_key_lookup)],
    token: Annotated[str | None, Header(alias="Cf-Access-Jwt-Assertion")] = None,
) -> None:
    """Refuse the request with 403 unless it carries a valid token for this Access application.

    Valid means: signed by Cloudflare's key for our team, not expired, issued by our team (`iss`)
    and meant for this application (`aud`). A sync function, so FastAPI runs it in a thread and
    the occasional key download doesn't block the event loop.
    """
    team, audience = settings.cf_access_team_domain, settings.cf_access_aud
    if not team and not audience:
        return  # Cloudflare Access isn't configured: local development
    if not token:
        raise HTTPException(403, "Sign in through Cloudflare Access.")
    try:
        jwt.decode(
            token,
            find_key(token),
            algorithms=ALGORITHMS,
            audience=audience,
            issuer=f"https://{team}",
            options={"require": ["exp", "iss", "aud"]},
        )
    except jwt.PyJWTError as exc:  # bad signature, expired, wrong iss or aud, keys unreachable
        raise HTTPException(403, "Invalid Cloudflare Access token.") from exc


def require_own_site(
    settings: Annotated[Settings, Depends(get_settings)],
    origin: Annotated[str | None, Header()] = None,
) -> None:
    """Refuse a request sent from a page on another website, which would carry my login too.

    CORS only stops such a page reading the answer. Browsers always say where a POST comes from;
    opening an address, as the login and the banks' way back do, carries no origin and passes."""
    if origin is not None and origin not in settings.frontend_origins:
        raise HTTPException(403, "Only the site itself may do this.")


@lru_cache
def _key_set(team: str) -> jwt.PyJWKClient:
    """Cloudflare's published public keys for the team. Cached; fetched again for an unknown kid."""
    return jwt.PyJWKClient(f"https://{team}/cdn-cgi/access/certs")
