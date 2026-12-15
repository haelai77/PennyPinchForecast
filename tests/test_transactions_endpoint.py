"""GET /transactions: newest first, filters, cursor paging that never skips or repeats, pages."""

from datetime import UTC, datetime

import pytest

from tests.seed import add_account, add_transactions, days

pytestmark = pytest.mark.anyio

NOV = datetime(2026, 11, 1, 9, tzinfo=UTC)


async def all_pages(client, **params) -> list[list[int]]:
    """Follow cursors through every page and return each page's transaction ids."""
    pages, cursor = [], None
    while True:
        query = {**params, **({"cursor": cursor} if cursor else {})}
        body = (await client.get("/api/transactions", params=query)).json()
        pages.append([t["id"] for t in body["items"]])
        cursor = body["next_cursor"]
        if cursor is None:
            return pages


async def test_newest_first(client, session):
    account = await add_account(session)
    old, new = await add_transactions(session, account, (NOV, "-1"), (NOV.replace(day=20), "-2"))

    body = (await client.get("/api/transactions")).json()

    assert [t["id"] for t in body["items"]] == [new, old]
    assert body["items"][0]["amount"] == "-2.0000"
    assert body["next_cursor"] is None


async def test_paging_visits_every_row_once_even_with_equal_timestamps(client, session):
    account = await add_account(session)
    # Five rows share one timestamp, so the id tie-break decides the order.
    ids = await add_transactions(
        session, account, *[(NOV, "-1")] * 5, *[(d, "-1") for d in days(NOV, 7)]
    )

    pages = await all_pages(client, limit=3)

    flat = [i for page in pages for i in page]
    assert sorted(flat) == sorted(ids)  # nothing skipped, nothing repeated
    assert [len(p) for p in pages] == [3, 3, 3, 3]


@pytest.mark.parametrize(
    ("params", "expected"),
    [
        ({"from": "2026-11-03", "to": "2026-11-04"}, ["3", "4"]),  # both ends inclusive
        ({"include_pending": "false"}, ["1", "2", "3", "4", "5"]),
        ({}, ["1", "2", "3", "4", "5", "pending"]),
    ],
    ids=["date-range", "booked-only", "everything"],
)
async def test_filters(client, session, params, expected):
    account = await add_account(session, name="Current")
    other = await add_account(session, name="Savings")
    await add_transactions(session, other, (NOV, "-99"))
    booked = await add_transactions(session, account, *[(d, "-1") for d in days(NOV, 5)])
    [pending] = await add_transactions(session, account, (NOV.replace(day=6), "-7"), pending=True)
    names = {**{i: str(n) for n, i in enumerate(booked, 1)}, pending: "pending"}

    body = (await client.get("/api/transactions", params={"account_id": account, **params})).json()

    assert sorted(names[t["id"]] for t in body["items"]) == expected


async def test_a_page_number_jumps_straight_to_that_page(client, session):
    account = await add_account(session)
    ids = await add_transactions(session, account, *[(d, "-1") for d in days(NOV, 7)])
    newest_first = ids[::-1]

    body = (await client.get("/api/transactions", params={"limit": 3, "page": 2})).json()

    assert [t["id"] for t in body["items"]] == newest_first[3:6]
    assert body["total"] == 7  # enough to say there are 3 pages


@pytest.mark.parametrize(
    ("params", "status"),
    [
        ({"account_id": 999}, 404),
        ({"from": "2026-11-05", "to": "2026-11-01"}, 422),
        ({"cursor": "not-a-cursor"}, 422),
        ({"limit": 201}, 422),
        ({"limit": 0}, 422),
        ({"page": 0}, 422),
        ({"page": 2, "cursor": "abc"}, 422),
    ],
    ids=[
        "unknown-account",
        "from-after-to",
        "bad-cursor",
        "limit-too-big",
        "limit-zero",
        "page-zero",
        "page-and-cursor",
    ],
)
async def test_bad_requests_are_rejected(client, params, status):
    response = await client.get("/api/transactions", params=params)

    assert response.status_code == status
