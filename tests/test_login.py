"""GET /api/login: back to the frontend after Cloudflare Access signs the browser in."""

import pytest

pytestmark = pytest.mark.anyio


async def test_login_sends_the_browser_back_to_the_page_it_came_from(client):
    response = await client.get("/api/login", params={"next": "http://localhost:5173/pennypinch"})

    assert response.status_code == 303
    assert response.headers["location"] == "http://localhost:5173/pennypinch"


async def test_without_next_it_goes_to_the_frontend(client):
    response = await client.get("/api/login")

    assert response.headers["location"] == "http://localhost:5173"


@pytest.mark.parametrize(
    "next_url",
    [
        "https://evil.example/pennypinch",
        "https://leo-j-lai.dev@evil.example/",  # looks like the site, goes elsewhere
        "//evil.example/",  # no scheme: the browser would keep the current one
        "http://leo-j-lai.dev/",  # right host, wrong scheme
    ],
    ids=["other-site", "userinfo-trick", "scheme-relative", "http-not-https"],
)
async def test_it_never_redirects_off_the_frontend(client, next_url):
    response = await client.get("/api/login", params={"next": next_url})

    assert response.status_code == 400
    assert "location" not in response.headers
