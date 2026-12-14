"""The Cloudflare Access check on /api: tokens are signed with a key made up for the test,
so Cloudflare is never contacted."""

import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.access import get_key_lookup
from app.main import app

pytestmark = pytest.mark.anyio

TEAM = "pennypinch.cloudflareaccess.com"
AUD = "test-aud-tag"
CLOUDFLARE_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def token(key=CLOUDFLARE_KEY, algorithm="RS256", **claims) -> str:
    """A token like Cloudflare's for our team and application, with `claims` changed."""
    payload = {"iss": f"https://{TEAM}", "aud": [AUD], "exp": int(time.time()) + 300}
    return jwt.encode(payload | claims, key, algorithm=algorithm)


@pytest.fixture
def access_on(override_settings):
    """Turn the check on, with Cloudflare's published keys replaced by the test key."""
    override_settings(cf_access_team_domain=TEAM, cf_access_aud=AUD)
    app.dependency_overrides[get_key_lookup] = lambda: lambda token: CLOUDFLARE_KEY.public_key()
    yield
    app.dependency_overrides.pop(get_key_lookup, None)


async def get_accounts(client, tok: str | None = None):
    """GET /api/accounts, with the Access header if `tok` is given."""
    headers = {"Cf-Access-Jwt-Assertion": tok} if tok else {}
    return await client.get("/api/accounts", headers=headers)


async def test_without_access_configured_the_api_is_open(client):
    """Local development: no Access settings, so no token is needed."""
    assert (await get_accounts(client)).status_code == 200


async def test_a_valid_token_is_let_in(client, access_on):
    """A token signed by our team's key, for our application and not expired, gets through."""
    assert (await get_accounts(client, token())).status_code == 200


@pytest.mark.parametrize(
    "bad",
    [
        None,
        token(key=OTHER_KEY),
        token(exp=int(time.time()) - 10),
        token(iss="https://someone-else.cloudflareaccess.com"),
        token(aud=["another-application"]),
        token(algorithm="none", key=None),
    ],
    ids=["missing", "forged", "expired", "other-team", "other-application", "unsigned"],
)
async def test_anything_else_is_refused(client, access_on, bad):
    """Each case breaks one check: present, signature, expiry, issuer, audience, algorithm."""
    assert (await get_accounts(client, bad)).status_code == 403


async def test_half_configured_access_refuses_rather_than_opening(client, override_settings):
    """With only one of the two settings, every request is refused rather than let through."""
    override_settings(cf_access_team_domain=TEAM, cf_access_aud="")

    assert (await get_accounts(client)).status_code == 403


async def test_public_routes_and_health_need_no_token(client, access_on):
    """/api/public and /health stay open while the rest of /api is locked."""
    assert (await client.get("/api/public/forecast-preview")).status_code == 404  # no data yet
    assert (await client.get("/health")).status_code == 200
