# Routers

Routers group related HTTP endpoints and are registered in `app/main.py`. Every path below is under `/api` and needs a Cloudflare Access token (`app/core/access.py`); `/api/public/*` is open to logged-out visitors, and `/health` stays at the root.

| File | Purpose |
| --- | --- |
| `__init__.py` | Marks this directory as a Python package. |
| `connections.py` | Starts TrueLayer authorisation, validates the returning callback and stores encrypted tokens in Postgres (one connection per bank). |
| `accounts.py` | `GET /api/accounts`: each account with its bank, newest balance, and balance a day, a week, 30 days and a year ago. |
| `transactions.py` | `GET /api/transactions`: newest first; filter by `account_id`, `from`/`to` (inclusive dates) and `include_pending`; `limit` up to 200; keyset paging with an opaque `next_cursor`. |
| `summary.py` | `GET /api/summary?month=YYYY-MM`: per currency, balance, money in, money out, net and spending by category (pending included). |
| `forecast.py` | `GET /api/forecast?days=30&currency=GBP`: daily predicted net worth across accounts (Trading 212 at market value, today's prices held flat ahead; `market_gain` says how much of the start is investment gain), the recurring payments behind it, the lowest point and whether it goes below zero, plus `chronos` (Chronos-2's median and 80% range) when the model file is installed, `history` (the actual total for up to a year before, for the chart), and `synced_at` (when any connection last synced). Each `scheduled` payment is on the day the line moves it to (pay due at a weekend arrives the Friday before) and carries its `category`, TrueLayer's payment type. Cached until the next sync. 404 before the first sync. |
| `preview.py` | `GET /api/public/preview` (no login): what the logged-out page draws, with nothing private in it. `forecast` is the default forecast's lines and ranges, with the last 60 days of history, on one shared 0–1 scale (null before the first sync); `accounts` gives each account's bank as a number ("Bank 1"), its type and whole-percent `share`; `payments` gives each recurring payment's day offset `x`, direction, whether it's big (at least a tenth of the largest payment, the page's own rule) and its account's index; `transaction_count` and `synced_at`. No amounts, balances, payees, descriptions, bank or account names, or dates. Takes no parameters, so visitors can't trigger new forecasts. |
| `reveal.py` | `POST /api/reveal` (form field `pin`): checks the PIN that shows real amounts on the page against `REVEAL_PIN` in `.env`. 204 right, 403 wrong, 429 after five wrong in a row (locked five minutes), 503 if no PIN is set. A guard against glances at a signed-in screen; it sits behind Access like the rest of `/api`. |
| `chat.py` | `POST /api/chat` (form fields `question`, `history` and `page`, the last two as JSON): streams the AI's answer as server-sent events, one JSON object each: `model` (which one is answering), `text`, `query`, `code`, `chart`, `image`, `page` (something for the page to show), `act` (clicks and typing for the browser to do, then ask again with `steps` and `results`) or `error`. 503 without `GEMINI_API_KEY` and `ANALYST_DATABASE_URL`. Also `POST /api/public/chat`, the same for visitors (no login): no data tools, a `pin` event when they ask about money, limits per visitor and per day, and off (503) unless `VISITOR_REQUESTS_A_DAY` is set. |
| `portfolio.py` | `POST /api/portfolio/rebuild` rebuilds the Trading 212 daily value history (409 before the first sync, 502 if a data source fails); `GET /api/portfolio/history?from&to` returns it, oldest first. |
| `sync.py` | `POST /api/sync`: syncs every connected bank, then Trading 212 if an API key is set, and returns one result each (`synced`, `reconnect_required`, `unavailable` or `failed`). Then refreshes the cached default forecast (a failure there is logged, not returned). |
| `goals.py` | `GET /api/goals`: my goals for the year, what's ticked, and the progress rings with what's behind them. `POST /api/goals/ticks` (form fields `action`, `day`, `done`): ticks or unticks an action for today or yesterday and returns the new progress; 422 for any other day or an unknown action, 403 from another website's page. `GET /api/goals/plan`: next week as JSON, or the rest of this one with `?week=this`, for an AI to plan a calendar from. `GET /api/public/goals` (no login): the visible areas and the rings' totals over those alone; a private area is only its public name and character, and nothing says when anything was done. The day is the UK's. 404 until a plan is loaded. |
| `session.py` | `GET /api/session`, `GET /api/login` and `GET /api/public/return`: see [Session](#session). |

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

## Session

`GET /api/session` answers 204 if the browser is logged in; Access answers for it if not.

`GET /api/login?next=<frontend page>` sits behind Cloudflare Access, so reaching it means the browser just signed in; it redirects (303) back to `next`. `next` must be on one of `FRONTEND_ORIGINS` (scheme and host exact), so it can't be used as an open redirect. `GET /api/public/return?next=` does the same with no login, for the way back after logging out.
