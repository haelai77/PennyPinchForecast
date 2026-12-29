"""GET /api/session, and the ways back to the frontend: /api/login after logging in, and
/api/public/return after logging out."""

import pytest

pytestmark = pytest.mark.anyio
both = pytest.mark.parametrize("path", ["/api/login", "/api/public/return"])


async def test_the_session_check_is_an_empty_yes(client):
    """Access answers for it when there's no login: see tests/test_goals.py."""
    response = await client.get("/api/session")

    assert (response.status_code, response.content) == (204, b"")


@both
async def test_it_sends_the_browser_back_to_the_page_it_came_from(client, path):
    response = await client.get(path, params={"next": "http://localhost:5173/pennypinch"})

    assert response.status_code == 303
    assert response.headers["location"] == "http://localhost:5173/pennypinch"


@both
async def test_without_next_it_goes_to_the_frontend(client, path):
    response = await client.get(path)

    assert response.headers["location"] == "http://localhost:5173"


@pytest.mark.parametrize(
    "next_url",
    [
        "https://evil.example/pennypinch",
        "https://leo-j-lai.dev@evil.example/",  # looks like the site, goes elsewhere
        "//evil.example/",  # no scheme: the browser would keep the current one
        "http://leo-j-lai.dev/",  # right host, wrong scheme
        "https://leo-j-lai.dev.evil.example/",
        "https://leo-j-lai.dev\\@evil.example/",  # browsers read the backslash as a slash
        "javascript:alert(1)",
        "http://[",  # not an address at all
    ],
    ids=[
        "other-site",
        "userinfo-trick",
        "scheme-relative",
        "http-not-https",
        "longer-host",
        "backslash",
        "script",
        "broken",
    ],
)
@both
async def test_it_never_redirects_off_the_frontend(client, path, next_url):
    response = await client.get(path, params={"next": next_url})

    assert response.status_code == 400
    assert "location" not in response.headers
