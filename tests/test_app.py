"""App wiring: error handlers, startup checks and access-log redaction installed by create_app()."""

import logging

import httpx
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.core.logging import ACCESS_LOGGER, RedactQueryString
from app.integrations.truelayer import TrueLayerBadResponse, TrueLayerUnavailable
from app.routers.connections import CALLBACK_PATH
from app.services.tokens import ReconnectRequired


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("error", "status", "message"),
    [
        (ReconnectRequired("first direct has no refresh token."), 409, "Reconnect the bank."),
        (TrueLayerUnavailable("down"), 503, "unavailable"),
        (TrueLayerBadResponse("odd"), 502, "returned an error"),
    ],
    ids=["reconnect", "unavailable", "other-truelayer-error"],
)
async def test_errors_from_any_endpoint_become_clear_responses(error, status, message):
    app = main.create_app()

    async def boom() -> None:
        """Raise the error under test."""
        raise error

    app.add_api_route("/boom", boom)
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.get("/boom")

    assert response.status_code == status
    assert message in response.json()["message"]


def test_create_app_installs_the_access_log_filter(caplog):
    main.create_app()

    logger = logging.getLogger(ACCESS_LOGGER)
    filters = [f for f in logger.filters if isinstance(f, RedactQueryString)]
    assert filters and CALLBACK_PATH in filters[0].paths

    with caplog.at_level(logging.INFO, logger=ACCESS_LOGGER):
        logger.info(
            '%s - "%s %s HTTP/%s" %d',
            "127.0.0.1:5000",
            "GET",
            f"{CALLBACK_PATH}?code=secret-code&state=secret-state",
            "1.1",
            200,
        )
    assert "secret" not in caplog.text


def test_startup_fails_without_a_usable_encryption_key(monkeypatch):
    def broken_key():
        """Fail as get_fernet does when the encryption key is missing."""
        raise ValueError("Set TOKEN_ENCRYPTION_KEY")

    monkeypatch.setattr(main, "get_fernet", broken_key)

    with pytest.raises(ValueError, match="TOKEN_ENCRYPTION_KEY"), TestClient(main.create_app()):
        pass


def test_lifespan_shares_one_http_client_and_closes_it():
    app = main.create_app()

    with TestClient(app):
        http = app.state.http
        assert app.state.truelayer_auth._http is http
        assert not http.is_closed

    assert http.is_closed


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("origin", "allowed"),
    [("https://leo-j-lai.dev", "https://leo-j-lai.dev"), ("https://evil.example", None)],
)
async def test_only_the_frontend_may_read_answers_from_the_browser(client, origin, allowed):
    response = await client.get("/health", headers={"Origin": origin})

    assert response.headers.get("access-control-allow-origin") == allowed


@pytest.mark.anyio
@pytest.mark.parametrize(
    "path", ["/sync", "/portfolio/rebuild", "/reveal", "/chat", "/goals/ticks"]
)
async def test_another_website_cannot_send_commands_with_my_login(client, path):
    response = await client.post(f"/api{path}", headers={"Origin": "https://evil.example"})

    assert response.status_code == 403


@pytest.mark.anyio
@pytest.mark.parametrize("headers", [{"Origin": "https://leo-j-lai.dev"}, {}])
async def test_my_own_site_and_opened_addresses_still_work(client, headers):
    """Opening an address (the login, the banks' way back) sends no Origin."""
    assert (await client.get("/api/session", headers=headers)).status_code == 204
