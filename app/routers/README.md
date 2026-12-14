# Routers

Routers group related HTTP endpoints and are registered in `app/main.py`. Every path below is under `/api` and needs a Cloudflare Access token (`app/core/access.py`); `/api/public/*` is open to logged-out visitors, and `/health` stays at the root.

| File | Purpose |
| --- | --- |
| `__init__.py` | Marks this directory as a Python package. |
| `connections.py` | Starts TrueLayer authorisation, validates the returning callback and stores encrypted tokens in Postgres (one connection per bank). |
| `accounts.py` | `GET /api/accounts`: each account with its bank and newest balance. |
| `transactions.py` | `GET /api/transactions`: newest first; filter by `account_id`, `from`/`to` (inclusive dates) and `include_pending`; `limit` up to 200; keyset paging with an opaque `next_cursor`. |
| `summary.py` | `GET /api/summary?month=YYYY-MM`: per currency, balance, money in, money out, net and spending by category (pending included). |
| `forecast.py` | `GET /api/forecast?days=30&currency=GBP`: daily predicted total across accounts, the recurring payments behind it, the lowest point and whether it goes below zero, plus `chronos` (Chronos-2's median and 80% range) when the model file is installed. Cached until the next sync. 404 before the first sync. `GET /api/public/forecast-preview` (no login) returns the default forecast's lines and ranges on one shared 0–1 scale, with no amounts, dates or payees, for the logged-out chart; it takes no parameters, so visitors can't trigger new forecasts. |
| `portfolio.py` | `POST /api/portfolio/rebuild` rebuilds the Trading 212 daily value history (409 before the first sync, 502 if a data source fails); `GET /api/portfolio/history?from&to` returns it, oldest first. |
| `sync.py` | `POST /api/sync`: syncs every connected bank, then Trading 212 if an API key is set, and returns one result each (`synced`, `reconnect_required`, `unavailable` or `failed`). Then refreshes the cached default forecast (a failure there is logged, not returned). |

`GET /api/connections/truelayer/start?bank=ob-first-direct` (or `ob-chase`) opens that bank's TrueLayer consent page directly; only these two banks are supported. Chase isn't listed in TrueLayer's picker and approves only in its mobile app, so start Chase on a phone. `GET /api/connections/truelayer/callback` receives the code and state after bank approval.

The start endpoint redirects users to truelayer with a random state value in the url as a query parameter and stored as a cookie in the browser i.e. in the backend:

```
response.set_cookie(
    key="truelayer_oauth_state",
    value="abc123",
    max_age=600,
    httponly=True,
    samesite="lax",
)
```

Then the user, via truelayer followed by approving bank connection, obtains an Oauth 2.0 authourisation code via a query param passed back via the callback endpoint given to truelayer at the beginning. 'The authorisation code flow'.

The callback endpoint then triggers to backend to consume the oauth code + state query params and exchange it for an access token and a refresh token with truelayer.
