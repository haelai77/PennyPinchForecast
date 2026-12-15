"""The background sync: only when the last sync is six hours old, and one failure doesn't end it."""

import asyncio
from datetime import UTC, datetime, timedelta
from unittest.mock import AsyncMock

import pytest

from app.models import Connection
from app.services import schedule

pytestmark = pytest.mark.anyio


@pytest.fixture
def run_rounds(session_maker, monkeypatch):
    """Run the background sync for some rounds with a fake sync; returns the fake."""

    async def run(rounds: int, outcomes: list | None = None) -> AsyncMock:
        """Stop the loop at the end of the last round."""
        fake_sync = AsyncMock(side_effect=outcomes, return_value=[])
        sleep = AsyncMock(side_effect=[None] * (rounds - 1) + [asyncio.CancelledError])
        monkeypatch.setattr(schedule, "sync_everything", fake_sync)
        monkeypatch.setattr(schedule.asyncio, "sleep", sleep)
        with pytest.raises(asyncio.CancelledError):
            await schedule.sync_forever(session_maker, None, None, None)
        return fake_sync

    return run


@pytest.mark.parametrize(("hours_ago", "syncs"), [(5, 0), (7, 1)])
async def test_syncs_once_the_last_sync_is_six_hours_old(session, run_rounds, hours_ago, syncs):
    last = datetime.now(UTC) - timedelta(hours=hours_ago)
    session.add(Connection(provider="truelayer", bank_id="ob-bank", last_synced_at=last))
    await session.commit()

    fake_sync = await run_rounds(1)

    assert fake_sync.await_count == syncs


async def test_a_failed_sync_is_tried_again_six_hours_later(run_rounds, monkeypatch):
    waits = await run_rounds(3, [RuntimeError("bank away")])
    assert waits.await_count == 1  # the hourly checks don't retry it early

    monkeypatch.setattr(schedule, "SYNC_AFTER", timedelta(0))
    retries = await run_rounds(2, [RuntimeError("bank away"), []])
    assert retries.await_count == 2
