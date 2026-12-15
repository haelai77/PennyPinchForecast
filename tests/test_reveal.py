"""POST /api/reveal: the PIN that shows real amounts."""

from collections.abc import Callable, Iterator

import pytest
from httpx import AsyncClient
from pydantic import SecretStr

from app.main import app
from app.routers.reveal import MAX_WRONG, WrongPins, get_wrong_pins

pytestmark = pytest.mark.anyio


@pytest.fixture(autouse=True)
def fresh_counter() -> Iterator[WrongPins]:
    """Each test starts with no wrong PINs."""
    counter = WrongPins()
    app.dependency_overrides[get_wrong_pins] = lambda: counter
    yield counter
    app.dependency_overrides.pop(get_wrong_pins, None)


@pytest.fixture
def pin_set(override_settings: Callable[..., None]) -> None:
    """A PIN of 2468."""
    override_settings(reveal_pin=SecretStr("2468"))


@pytest.mark.usefixtures("pin_set")
async def test_the_right_pin_is_accepted(client: AsyncClient) -> None:
    assert (await client.post("/api/reveal", json={"pin": "2468"})).status_code == 204


@pytest.mark.usefixtures("pin_set")
async def test_a_wrong_pin_is_refused(client: AsyncClient) -> None:
    assert (await client.post("/api/reveal", json={"pin": "1111"})).status_code == 403


@pytest.mark.usefixtures("pin_set")
async def test_too_many_wrong_pins_lock_out_even_the_right_one(client: AsyncClient) -> None:
    for _ in range(MAX_WRONG):
        await client.post("/api/reveal", json={"pin": "1111"})
    assert (await client.post("/api/reveal", json={"pin": "2468"})).status_code == 429


async def test_without_a_pin_set_nothing_is_revealed(client: AsyncClient) -> None:
    assert (await client.post("/api/reveal", json={"pin": "2468"})).status_code == 503


@pytest.mark.usefixtures("pin_set")
async def test_a_pin_must_be_digits(client: AsyncClient) -> None:
    assert (await client.post("/api/reveal", json={"pin": "abcd"})).status_code == 422
