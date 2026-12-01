"""Async database access: shared engine and pool, session factory, per-request session."""

from collections.abc import AsyncGenerator
from functools import lru_cache

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import get_settings


@lru_cache
def get_engine() -> AsyncEngine:
    """Create the shared connection pool on first use."""
    url = get_settings().database_url.get_secret_value()
    if not url.strip():
        raise RuntimeError("Set DATABASE_URL in .env (see .env.example).")
    # pre_ping replaces connections dropped while the database was idle (e.g. Neon scale-to-zero).
    return create_async_engine(url, pool_pre_ping=True)


@lru_cache
def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    """The shared session factory; expire_on_commit=False keeps objects readable after commit."""
    return async_sessionmaker(get_engine(), expire_on_commit=False)


async def get_session() -> AsyncGenerator[AsyncSession]:
    """FastAPI dependency: one session per request."""
    async with get_sessionmaker()() as session:
        yield session


async def dispose_engine() -> None:
    """Close pooled connections on shutdown, if the engine was ever created."""
    if get_engine.cache_info().currsize:
        await get_engine().dispose()
