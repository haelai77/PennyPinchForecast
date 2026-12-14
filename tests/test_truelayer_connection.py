"""The bank connection flow: start → TrueLayer → callback, with state and tokens in Postgres."""

import hashlib
import logging
from datetime import UTC, datetime, timedelta
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx
from pydantic import SecretStr
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.crypto import decrypt
from app.integrations.truelayer.auth import SCOPES, TOKEN_URL
from app.integrations.truelayer.data import ACCOUNTS_URL, ME_URL
from app.models import Connection, OAuthAttempt
from app.repositories.oauth_attempts import create_oauth_attempt

pytestmark = pytest.mark.anyio

START_PATH = "/api/connections/truelayer/start"
START = f"{START_PATH}?bank=ob-first-direct"
CALLBACK = "/api/connections/truelayer/callback"
COOKIE = "truelayer_oauth_state"


def token_response(access: str = "access-1", refresh: str = "refresh-1") -> httpx.Response:
    """A successful token endpoint response."""
    return httpx.Response(
        200,
        json={
            "access_token": access,
            "refresh_token": refresh,
            "expires_in": 3600,
            "token_type": "Bearer",
        },
    )


def me_response(bank_id: str = "ob-first-direct", name: str = "first direct") -> httpx.Response:
    """A /me response for the given bank."""
    return httpx.Response(
        200,
        json={
            "results": [
                {
                    "provider": {"provider_id": bank_id, "display_name": name},
                    "consent_expires_at": "2027-02-19T00:00:00Z",
                }
            ]
        },
    )


def no_accounts() -> respx.Route:
    """The first sync after connecting: a bank with no accounts, so it imports nothing."""
    return respx.get(ACCOUNTS_URL).mock(return_value=httpx.Response(200, json={"results": []}))


def state_cookie(response: httpx.Response):
    """The OAuth state cookie the response sets."""
    cookie = SimpleCookie()
    for header in response.headers.get_list("set-cookie"):
        cookie.load(header)
    return cookie[COOKIE]


def state_from(response: httpx.Response) -> str:
    """The `state` parameter of the redirect's URL."""
    return parse_qs(urlparse(response.headers["location"]).query)["state"][0]


async def start(client: httpx.AsyncClient) -> str:
    """Call the start endpoint and return the state it sent to TrueLayer."""
    response = await client.get(START)
    assert response.status_code == 302
    client.cookies.clear()  # callbacks below send the cookie explicitly
    return state_from(response)


async def callback(
    client: httpx.AsyncClient, state: str | None, cookie: str | None = "same", **params: str
) -> httpx.Response:
    """Call the callback. cookie="same" sends a cookie matching state; None sends none."""
    query = {**params, **({"state": state} if state is not None else {})}
    value = state if cookie == "same" else cookie
    headers = {"cookie": f"{COOKIE}={value}"} if value is not None else {}
    return await client.get(CALLBACK, params=query, headers=headers)


async def count(session: AsyncSession, model: type) -> int:
    """Count the model's rows."""
    return await session.scalar(select(func.count()).select_from(model)) or 0


# --- start --------------------------------------------------------------------------------


async def test_start_redirects_to_truelayer_with_required_parameters(client):
    response = await client.get(START)

    location = urlparse(response.headers["location"])
    query = {k: v[0] for k, v in parse_qs(location.query).items()}
    assert (location.scheme, location.netloc) == ("https", "auth.truelayer.com")
    assert query["response_type"] == "code"
    assert query["client_id"] == "test-client-id"
    assert query["redirect_uri"] == "http://test/api/connections/truelayer/callback"
    assert query["scope"] == SCOPES
    assert "offline_access" in query["scope"].split()  # needed for refresh tokens
    assert len(query["state"]) >= 43  # 32 random bytes, URL-safe base64


@pytest.mark.parametrize("bank", ["ob-first-direct", "ob-chase"])
async def test_start_opens_the_chosen_bank_directly(client, bank):
    """The picker is skipped: Chase works but isn't listed in it."""
    response = await client.get(START_PATH, params={"bank": bank})

    query = parse_qs(urlparse(response.headers["location"]).query)
    assert (query["provider_id"], query["providers"]) == ([bank], ["uk-ob-all"])


@pytest.mark.parametrize("params", [{}, {"bank": "ob-monzo"}], ids=["no-bank", "unsupported-bank"])
async def test_start_only_offers_supported_banks(client, params):
    assert (await client.get(START_PATH, params=params)).status_code == 422


async def test_start_sets_a_locked_down_state_cookie(client):
    response = await client.get(START)

    cookie = state_cookie(response)
    assert cookie.value == state_from(response)
    assert cookie["path"] == "/api/connections/truelayer"
    assert cookie["httponly"] is True
    assert cookie["samesite"].lower() == "lax"
    assert cookie["max-age"] == "600"
    assert not cookie["secure"]  # http redirect URI in tests
    assert response.headers["cache-control"] == "no-store"


async def test_cookie_is_secure_when_redirect_uri_is_https(client, override_settings):
    override_settings(truelayer_redirect_uri="https://finance.example.com/callback")

    response = await client.get(START)

    assert state_cookie(response)["secure"] is True


async def test_start_stores_only_a_hash_of_the_state(client, session):
    response = await client.get(START)

    stored = (await session.scalars(select(OAuthAttempt))).all()
    expected = hashlib.sha256(state_from(response).encode()).hexdigest()
    assert [a.state_hash for a in stored] == [expected]


@pytest.mark.parametrize(
    "changes",
    [
        {"truelayer_client_id": ""},
        {"truelayer_client_secret": SecretStr("")},
    ],
    ids=["no-client-id", "no-client-secret"],
)
async def test_start_refuses_when_misconfigured(client, session, override_settings, changes):
    override_settings(**changes)

    response = await client.get(START)

    assert response.status_code == 503
    assert await count(session, OAuthAttempt) == 0


# --- callback: success --------------------------------------------------------------------


@respx.mock
async def test_successful_callback_stores_encrypted_tokens(client, session):
    no_accounts()
    token_route = respx.post(TOKEN_URL).mock(return_value=token_response())
    me_route = respx.get(ME_URL).mock(return_value=me_response())
    state = await start(client)

    response = await callback(client, state, code="auth-code")

    assert response.status_code == 200
    assert response.json() == {
        "message": "Connected first direct. Imported 0 transactions from 0 accounts."
    }
    assert "access-1" not in response.text
    cleared = state_cookie(response)
    assert cleared["max-age"] == "0"
    assert cleared["path"] == "/api/connections/truelayer"  # browsers only delete a matching path
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["referrer-policy"] == "no-referrer"

    form = parse_qs(token_route.calls.last.request.content.decode())
    assert {k: v[0] for k, v in form.items()} == {
        "grant_type": "authorization_code",
        "code": "auth-code",
        "redirect_uri": "http://test/api/connections/truelayer/callback",
        "client_id": "test-client-id",
        "client_secret": "test-client-secret",
    }
    assert me_route.calls.last.request.headers["authorization"] == "Bearer access-1"

    conn = await session.scalar(select(Connection))
    assert conn.bank_id == "ob-first-direct"
    assert conn.access_token != "access-1"  # stored encrypted
    assert decrypt(conn.access_token) == "access-1"
    assert decrypt(conn.refresh_token) == "refresh-1"
    assert conn.consent_expires_at == datetime(2027, 2, 19, tzinfo=UTC)
    assert await count(session, OAuthAttempt) == 0  # attempt consumed


@respx.mock
async def test_browser_cookie_jar_carries_the_state(client):
    no_accounts()
    """No hand-built cookie: proves the cookie's path really reaches the callback."""
    respx.post(TOKEN_URL).mock(return_value=token_response())
    respx.get(ME_URL).mock(return_value=me_response())
    started = await client.get(START)

    response = await client.get(CALLBACK, params={"state": state_from(started), "code": "c"})

    assert response.status_code == 200
    assert COOKIE not in client.cookies  # and the callback really removed it


@respx.mock
async def test_reconnecting_the_same_bank_replaces_its_details(client, session):
    no_accounts()
    respx.post(TOKEN_URL).mock(
        side_effect=[
            token_response("access-1", "refresh-1"),
            token_response("access-2", "refresh-2"),
        ]
    )
    renamed = me_response(name="first direct (renamed)")
    renamed_body = renamed.json()
    renamed_body["results"][0]["consent_expires_at"] = "2027-05-20T00:00:00Z"
    respx.get(ME_URL).mock(side_effect=[me_response(), httpx.Response(200, json=renamed_body)])

    await callback(client, await start(client), code="code-1")
    first = await session.scalar(select(Connection))
    first_updated = first.updated_at
    await callback(client, await start(client), code="code-2")

    rows = (
        await session.scalars(select(Connection).execution_options(populate_existing=True))
    ).all()
    assert len(rows) == 1
    row = rows[0]
    assert decrypt(row.access_token) == "access-2"
    assert decrypt(row.refresh_token) == "refresh-2"
    assert row.bank_name == "first direct (renamed)"
    assert row.consent_expires_at == datetime(2027, 5, 20, tzinfo=UTC)
    assert row.updated_at > first_updated


@respx.mock
async def test_reconnect_without_a_refresh_token_keeps_the_stored_one(client, session):
    no_accounts()
    no_refresh = httpx.Response(
        200, json={"access_token": "access-2", "expires_in": 3600, "token_type": "Bearer"}
    )
    respx.post(TOKEN_URL).mock(side_effect=[token_response(), no_refresh])
    respx.get(ME_URL).mock(return_value=me_response())

    await callback(client, await start(client), code="code-1")
    await callback(client, await start(client), code="code-2")

    row = await session.scalar(select(Connection))
    assert decrypt(row.access_token) == "access-2"
    assert decrypt(row.refresh_token) == "refresh-1"


@respx.mock
async def test_a_second_bank_gets_its_own_connection(client, session):
    no_accounts()
    respx.post(TOKEN_URL).mock(return_value=token_response())
    respx.get(ME_URL).mock(side_effect=[me_response(), me_response("ob-chase", "Chase")])

    await callback(client, await start(client), code="code-1")
    await callback(client, await start(client), code="code-2")

    bank_ids = (await session.scalars(select(Connection.bank_id))).all()
    assert sorted(bank_ids) == ["ob-chase", "ob-first-direct"]


@respx.mock
async def test_failed_first_import_keeps_the_connection(client, session):
    respx.post(TOKEN_URL).mock(return_value=token_response())
    respx.get(ME_URL).mock(return_value=me_response())
    respx.get(ACCOUNTS_URL).mock(return_value=httpx.Response(503))

    response = await callback(client, await start(client), code="auth-code")

    assert response.status_code == 200
    assert "importing its history failed (unavailable)" in response.json()["message"]
    assert await count(session, Connection) == 1  # /sync can retry later


# --- callback: rejected before TrueLayer is called -----------------------------------------


@respx.mock
@pytest.mark.parametrize(
    ("state", "cookie"),
    [("STARTED", None), (None, "STARTED"), ("STARTED", "different-state")],
    ids=["no-cookie", "no-state-param", "cookie-mismatch"],
)
async def test_state_check_failures_leave_the_attempt_unused(client, session, state, cookie):
    token_route = respx.post(TOKEN_URL).mock(return_value=token_response())
    started = await start(client)

    response = await callback(
        client,
        started if state == "STARTED" else state,
        started if cookie == "STARTED" else cookie,
        code="auth-code",
    )

    assert response.status_code == 400
    assert not token_route.called
    assert await count(session, OAuthAttempt) == 1  # an attacker can't burn the real attempt


@respx.mock
async def test_state_that_was_never_started_is_rejected(client):
    token_route = respx.post(TOKEN_URL).mock(return_value=token_response())

    response = await callback(client, "made-up-state", code="auth-code")

    assert response.status_code == 400
    assert not token_route.called


async def test_starting_clears_out_expired_attempts(client, session):
    await create_oauth_attempt(session, "old-state", now=datetime.now(UTC) - timedelta(minutes=11))
    await session.commit()

    await start(client)

    assert await count(session, OAuthAttempt) == 1  # only the new one


@respx.mock
async def test_callback_cannot_be_replayed(client):
    no_accounts()
    token_route = respx.post(TOKEN_URL).mock(return_value=token_response())
    respx.get(ME_URL).mock(return_value=me_response())
    state = await start(client)

    first = await callback(client, state, code="auth-code")
    second = await callback(client, state, code="auth-code")

    assert (first.status_code, second.status_code) == (200, 400)
    assert token_route.call_count == 1


@respx.mock
async def test_expired_attempt_is_rejected(client, session):
    token_route = respx.post(TOKEN_URL).mock(return_value=token_response())
    await create_oauth_attempt(session, "old-state", now=datetime.now(UTC) - timedelta(minutes=11))
    await session.commit()

    response = await callback(client, "old-state", code="auth-code")

    assert response.status_code == 400
    assert not token_route.called


@pytest.mark.parametrize(
    ("params", "message"),
    [({"error": "access_denied"}, "cancelled or denied"), ({}, "did not return")],
    ids=["denied", "no-code"],
)
async def test_callback_without_a_usable_code_consumes_the_attempt(
    client, session, params, message
):
    response = await callback(client, await start(client), **params)

    assert response.status_code == 400
    assert message in response.json()["message"]
    assert await count(session, OAuthAttempt) == 0


async def test_callback_needs_the_client_secret(client, session, override_settings):
    state = await start(client)
    override_settings(truelayer_client_secret=SecretStr(""))

    response = await callback(client, state, code="auth-code")

    assert response.status_code == 503
    assert await count(session, Connection) == 0


# --- callback: TrueLayer failures ----------------------------------------------------------


@respx.mock
@pytest.mark.parametrize(
    ("token", "me"),
    [
        (httpx.Response(400, json={"error": "invalid_grant"}), None),
        (httpx.Response(503), None),
        (httpx.ConnectTimeout("timed out"), None),
        (httpx.Response(200, json={"access_token": "a", "expires_in": 3600}), None),
        (None, httpx.Response(401)),
        (None, httpx.Response(200, json={"results": []})),
        (None, httpx.Response(200, json={"results": [{"provider": {}}]})),
        (None, httpx.ConnectError("down")),
    ],
    ids=[
        "token-rejected",
        "token-server-error",
        "token-timeout",
        "token-missing-token-type",
        "me-rejected",
        "me-empty",
        "me-malformed",
        "me-unreachable",
    ],
)
async def test_truelayer_failures_return_502_and_store_nothing(client, session, token, me):
    respx.post(TOKEN_URL).mock(side_effect=[token if token is not None else token_response()])
    respx.get(ME_URL).mock(side_effect=[me if me is not None else me_response()])
    state = await start(client)

    response = await callback(client, state, code="auth-code")

    assert response.status_code == 502
    assert await count(session, Connection) == 0
    assert await count(session, OAuthAttempt) == 0  # still consumed: no retry with the same code


@respx.mock
async def test_truelayer_error_log_is_redacted_and_single_line(client, caplog):
    description = "bad code auth-code-SECRET for test-client-secret\nsecond line"
    respx.post(TOKEN_URL).mock(
        return_value=httpx.Response(
            400, json={"error": "invalid_grant", "error_description": description}
        )
    )
    state = await start(client)

    with caplog.at_level(logging.WARNING, logger="app.integrations.truelayer.auth"):
        await callback(client, state, code="auth-code-SECRET")

    messages = [r.getMessage() for r in caplog.records]
    assert len(messages) == 1
    assert "[REDACTED]" in messages[0]
    assert "auth-code-SECRET" not in messages[0]
    assert "test-client-secret" not in messages[0]
    assert "\n" not in messages[0]
