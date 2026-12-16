"""Test setup: a throwaway Postgres database per run, built by the real migrations.

Settings are overridden before the app is imported, because the app reads them at import time.
"""

import os
import time
import uuid
from collections.abc import AsyncGenerator, Callable, Iterator
from pathlib import Path
from typing import Annotated

import httpx
import psycopg
import pytest
from alembic import command
from alembic.config import Config
from cryptography.fernet import Fernet
from fastapi import Depends
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import Settings

ROOT = Path(__file__).resolve().parents[1]
LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def _server_url() -> URL:
    """The Postgres server to create test databases on (TEST_DATABASE_URL or the dev URL)."""
    raw = os.environ.get("TEST_DATABASE_URL") or Settings().database_url.get_secret_value()
    if not raw:
        raise RuntimeError("Set DATABASE_URL in .env (or TEST_DATABASE_URL) to run the tests.")
    url = make_url(raw)
    if url.host not in LOCAL_HOSTS and os.environ.get("ALLOW_REMOTE_TEST_DB") != "1":
        raise RuntimeError(
            f"Refusing to create test databases on {url.host}. "
            "Set ALLOW_REMOTE_TEST_DB=1 if that is really intended."
        )
    return url


SERVER_URL = _server_url()
TEST_DB_PREFIX = "pennypinch_test_"
STALE_AFTER_SECONDS = 3600


def new_test_db_name() -> str:
    """A unique name with its creation time, so leftovers from killed runs can be found."""
    return f"{TEST_DB_PREFIX}{int(time.time())}_{uuid.uuid4().hex[:8]}"


def database_url_for(name: str) -> str:
    """The test server's URL for the named database, password included."""
    return SERVER_URL.set(database=name).render_as_string(hide_password=False)


# A brand-new database for every run: parallel runs can't collide, and no existing
# database is ever truncated or dropped.
TEST_DB_NAME = new_test_db_name()
TEST_DB_URL_STR = database_url_for(TEST_DB_NAME)
ADMIN_URL_STR = SERVER_URL.set(drivername="postgresql", database="postgres").render_as_string(
    hide_password=False
)

os.environ.update(
    DATABASE_URL=TEST_DB_URL_STR,
    TOKEN_ENCRYPTION_KEY=Fernet.generate_key().decode(),
    TRUELAYER_CLIENT_ID="test-client-id",
    TRUELAYER_CLIENT_SECRET="test-client-secret",
    TRUELAYER_REDIRECT_URI="http://test/api/connections/truelayer/callback",
    # Never reach a real Trading 212 account from tests, whatever .env contains.
    TRADING212_API_KEY="",
    TRADING212_API_SECRET="",
    # Rules forecast only: the real Chronos-2 file is slow to load and isn't ours to test.
    CHRONOS_MODEL_PATH="/nonexistent/chronos-2.onnx",
    # Never start the background sync in tests, whatever .env contains.
    AUTO_SYNC="false",
    # Cloudflare Access check off, whatever .env contains; tests/test_access.py turns it on.
    CF_ACCESS_TEAM_DOMAIN="",
    CF_ACCESS_AUD="",
    # No real PIN in tests; tests/test_reveal.py sets its own.
    REVEAL_PIN="",
    # Never ask the real Gemini; tests/test_chat.py sets its own key and a fake reply.
    GEMINI_API_KEY="",
    ANALYST_DATABASE_URL="",
)

from app.core.config import get_settings  # noqa: E402
from app.core.crypto import get_fernet  # noqa: E402
from app.core.db import get_engine, get_session  # noqa: E402
from app.dependencies import (  # noqa: E402
    build_truelayer_auth,
    get_http_client,
    get_truelayer_auth,
    new_http_client,
)
from app.integrations.truelayer import TrueLayerAuthClient  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Base  # noqa: E402
from scripts.create_analyst import create_analyst  # noqa: E402

for cached in (get_settings, get_fernet, get_engine):
    cached.cache_clear()


def alembic_config(database_url: str = TEST_DB_URL_STR) -> Config:
    """An Alembic config that migrates the given database."""
    config = Config(str(ROOT / "alembic.ini"))
    config.attributes["database_url"] = database_url  # read by alembic/env.py
    return config


def create_database(name: str) -> None:
    """Create an empty database on the test server."""
    with psycopg.connect(ADMIN_URL_STR, autocommit=True) as conn:
        conn.execute(f'CREATE DATABASE "{name}"')


def drop_database(name: str) -> None:
    """Drop the database, disconnecting anyone still using it."""
    with psycopg.connect(ADMIN_URL_STR, autocommit=True) as conn:
        conn.execute(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def drop_stale_test_databases() -> None:
    """Remove test databases left by killed runs: over an hour old and with no connections."""
    cutoff = time.time() - STALE_AFTER_SECONDS
    with psycopg.connect(ADMIN_URL_STR, autocommit=True) as conn:
        rows = conn.execute(
            "SELECT datname FROM pg_database WHERE datname LIKE %s "
            "AND datname NOT IN (SELECT datname FROM pg_stat_activity WHERE datname IS NOT NULL)",
            (TEST_DB_PREFIX + "%",),
        ).fetchall()
        for (name,) in rows:
            created = name.removeprefix(TEST_DB_PREFIX).split("_")[0]
            if created.isdigit() and int(created) < cutoff:
                conn.execute(f'DROP DATABASE IF EXISTS "{name}"')


@pytest.fixture(scope="session", autouse=True)
def test_database() -> Iterator[None]:
    """Create this run's database, migrate it to head, and drop it afterwards."""
    drop_stale_test_databases()
    create_database(TEST_DB_NAME)
    try:
        command.upgrade(alembic_config(), "head")
        yield
    finally:
        drop_database(TEST_DB_NAME)


@pytest.fixture(autouse=True)
def clean_tables() -> None:
    """Empty every table and reset ids before each test."""
    engine = create_engine(TEST_DB_URL_STR, poolclass=NullPool)
    with engine.begin() as conn:
        names = ", ".join(t.name for t in Base.metadata.sorted_tables)
        conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    engine.dispose()


@pytest.fixture(scope="session")
def analyst_url(test_database: None) -> Iterator[str]:
    """The AI's read-only login, made by the real script under a name of this run's own."""
    role = f"analyst_{TEST_DB_NAME}"
    yield create_analyst(TEST_DB_URL_STR, role)
    plain = make_url(TEST_DB_URL_STR).set(drivername="postgresql")
    with psycopg.connect(plain.render_as_string(hide_password=False)) as conn:
        conn.execute(f'DROP OWNED BY "{role}"')
        conn.execute(f'DROP ROLE "{role}"')


@pytest.fixture
def anyio_backend() -> str:
    """Run async tests on asyncio."""
    return "asyncio"


@pytest.fixture
async def session_maker() -> AsyncGenerator[async_sessionmaker[AsyncSession]]:
    """A session factory on the test database, disposed after the test."""
    # NullPool: each test has its own event loop, so connections must not be reused across tests.
    engine = create_async_engine(TEST_DB_URL_STR, poolclass=NullPool)
    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


@pytest.fixture
async def session(
    session_maker: async_sessionmaker[AsyncSession],
) -> AsyncGenerator[AsyncSession]:
    """A database session for the test."""
    async with session_maker() as s:
        yield s


@pytest.fixture
async def http() -> AsyncGenerator[httpx.AsyncClient]:
    """The outgoing HTTP client the lifespan would create. respx intercepts its requests."""
    async with new_http_client() as c:
        yield c


@pytest.fixture
def truelayer_auth(http: httpx.AsyncClient) -> TrueLayerAuthClient:
    """A TrueLayer auth client built from the current settings."""
    return build_truelayer_auth(http, get_settings())


@pytest.fixture
async def client(
    session_maker: async_sessionmaker[AsyncSession], http: httpx.AsyncClient
) -> AsyncGenerator[httpx.AsyncClient]:
    """Calls the app in-process. ASGITransport skips the lifespan, so its objects are injected."""

    async def override_session() -> AsyncGenerator[AsyncSession]:
        """Give each request its own session on the test database."""
        async with session_maker() as s:
            yield s

    def override_auth(settings: Annotated[Settings, Depends(get_settings)]) -> TrueLayerAuthClient:
        """Build the auth client from whatever settings the test has set."""
        return build_truelayer_auth(http, settings)  # follows override_settings below

    app.dependency_overrides[get_session] = override_session
    app.dependency_overrides[get_http_client] = lambda: http
    app.dependency_overrides[get_truelayer_auth] = override_auth
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def override_settings() -> Iterator[Callable[..., None]]:
    """Call with field=value pairs to change the settings endpoints see in one test."""

    def apply(**changes: object) -> None:
        """Make endpoints see the settings with these fields changed."""
        patched = get_settings().model_copy(update=changes)
        app.dependency_overrides[get_settings] = lambda: patched

    yield apply
    app.dependency_overrides.pop(get_settings, None)
