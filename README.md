# PennyPinch

[![CI](https://github.com/haelai77/PennyPinchForecast/actions/workflows/ci.yml/badge.svg)](https://github.com/haelai77/PennyPinchForecast/actions/workflows/ci.yml)

A personal finance backend that syncs my UK bank accounts and investments, and forecasts my net worth 30 days ahead, with a rules engine and Amazon's Chronos-2 model side by side.

- **Syncs** first direct and Chase through TrueLayer open banking, and Trading 212 through its API.
- **Forecasts** each day's total: recurring payments on their real dates plus everyday spending, with an 80% range, next to Chronos-2's own forecast.
- **Values investments** at market price, from a rebuilt day-by-day history of the Trading 212 portfolio.
- **Answers questions** in a chat that stays over every page of the site: Gemini writes the SQL, a read-only login that can't see bank tokens runs it, and it can chart the result or move the page to what it's describing.
- **Serves** a small JSON API for the PennyPinch page on my portfolio site, behind Cloudflare Access. Visitors who aren't logged in get a preview with every amount, name and date removed.

[![The balance so far, then 30 days forecast by the rules engine and Chronos-2, each with a shaded 80% range. Amounts are blurred.](docs/forecast.png)](https://leo-j-lai.dev/projects/pennypinch)

*The [live page](https://leo-j-lai.dev/projects/pennypinch), with amounts hidden.*

## How it fits together

```mermaid
flowchart LR
    Banks[first direct, Chase] -->|TrueLayer| API
    T212[Trading 212] --> API
    API[FastAPI + Chronos-2] <--> DB[(Postgres)]
    Page[Portfolio page] -->|Cloudflare Access| Tunnel[Cloudflare Tunnel] --> API
```

The API never opens an inbound port: `cloudflared` dials out to Cloudflare, and Cloudflare Access handles the login. The app checks Access's signed token on every `/api` route, so nothing reaches it unauthenticated except `/api/public/*` and `/health`.

## Stack

| Layer | Choice | Why |
| --- | --- | --- |
| API | FastAPI, Pydantic, Python 3.12 | Typed requests and responses, async throughout |
| Data | PostgreSQL 18, SQLAlchemy 2 (async), Alembic, psycopg 3 | Bank tokens encrypted at rest (Fernet) |
| Bank data | TrueLayer Data API (OAuth 2.0) | first direct and Chase; tokens refresh themselves, reconnects are flagged |
| Investments | Trading 212 API, Yahoo Finance prices, Frankfurter exchange rates, OpenFIGI | Rebuilds the portfolio's value in pounds for every past day |
| Forecasting | Rules engine (numpy) and Chronos-2 on ONNX Runtime | Chronos runs on CPU with no PyTorch, in about 290 MB of packages |
| AI chat | Gemini 4 Hydrogen (free tier), then 3.8 and 3.6 Flash, Flash-Lite and Gemma 4 as each runs out or is slow to start | Writes SQL and charts from plain questions; asks Google not to keep the conversation |
| Access | Cloudflare Tunnel and Access, PyJWT | No open ports and no login code of our own |
| Tooling | uv, ruff, pytest, respx, Docker | Tests run against a throwaway Postgres and never touch a real bank |
| CI and deploys | GitHub Actions, Oracle Run Command | Lint and test on every push; on `main`, build the arm64 image, push it to `ghcr.io/haelai77/pennypinch-api` and deploy it to the VM |

## The forecast

The **rules engine** finds payments on a schedule (monthly within a few days, or at a steady interval), projects them onto their next dates, moves weekend paydays to the Friday before, and adds the everyday spending rate. Its 80% range comes from how far its own past forecasts were off.

**Chronos-2** reads the last 512 days of the total balance, with the rules' schedule and payday as known-future inputs, and gives a median and 10th–90th percentile range.

Both were chosen by backtest: a 30-day forecast from every week since mid-2022, scored against what actually happened. The rules engine beat naive, drift and TimesFM 3. The results and the method are in [app/forecasting](app/forecasting/README.md#why-this-forecast).

## API

Every route is under `/api` and needs Cloudflare Access, except those under `/api/public`.

| Route | What it does |
| --- | --- |
| `GET /api/forecast` | The daily forecast, its recurring payments, lowest point, Chronos-2 line and up to a year of history. Cached until the next sync. |
| `GET /api/accounts`, `/api/transactions`, `/api/summary` | Accounts with balances, paged transactions, and a monthly summary by category |
| `POST /api/sync` | Syncs every bank and Trading 212, then refreshes the forecast |
| `POST /api/portfolio/rebuild` | Rebuilds Trading 212's daily value history |
| `GET /api/connections/truelayer/start` | Connects a bank through TrueLayer |
| `POST /api/reveal` | Checks the PIN that shows real amounts on the page |
| `POST /api/chat` | Asks the AI a question and streams its answer, the queries it ran, charts, page moves and the pages it wants to read |
| `POST /api/public/chat` | The same for visitors: a guide to the site that can't reach the bank data |
| `GET /api/public/preview` | Open to everyone: the forecast's shape on a 0–1 scale, account shares and payment timing, with no amounts, names or dates |
| `GET /api/goals`, `/api/goals/plan`, `POST /api/goals/ticks` | My goals for the year and how they're going, the coming week as JSON, and ticking things off |
| `GET /api/public/goals` | Open to everyone: the goals I share, with totals only |
| `GET /api/session` | Whether this browser is logged in |

Details of each route are in [app/routers](app/routers/README.md). With the API running, interactive docs are at `/docs`.

## Run it locally

Needs [uv](https://docs.astral.sh/uv/) and Docker. Copy `.env.example` to `.env` and fill it in, then:

```bash
uv sync
docker compose up -d db
uv run alembic upgrade head
uv run python -m scripts.download_chronos   # optional: Chronos-2, about 480 MB
uv run python -m scripts.create_analyst     # optional: the AI chat's read-only login (also needs GEMINI_API_KEY)
uv run python -m scripts.load_goals data/goals-2027.json   # optional: the goals page's plan (private, not in Git)
uv run fastapi dev app/main.py
```

Then open the [API docs](http://localhost:8000/docs) or the [health check](http://localhost:8000/health).

Tests, lint and format:

```bash
uv run pytest
uv run ruff check .
uv run ruff format .
```

Each test run builds its own throwaway database with the real migrations and drops it afterwards. The tests refuse to run against a non-local server unless `ALLOW_REMOTE_TEST_DB=1`.

## Run it in Docker

CI publishes the API image to the GitHub Container Registry on every push to `main`: [`ghcr.io/haelai77/pennypinch-api`](https://github.com/haelai77/PennyPinchForecast/pkgs/container/pennypinch-api), for arm64, tagged `latest` and `sha-<commit>`. It holds no secrets, so it's public:

```bash
docker pull ghcr.io/haelai77/pennypinch-api:latest
```

Or build and run it yourself with Postgres:

```bash
docker compose up -d --build
```

This starts Postgres and the API image. The image holds the app, the migrations and the Chronos-2 model, downloaded at build time and checked against its SHA-256. It runs as a non-root user, upgrades the database on start and serves on `127.0.0.1:8000`. It builds for `amd64` and `arm64`; CI publishes the arm64 one.

To put it online through Cloudflare:

1. In Zero Trust, create a tunnel and put its token in `.env` as `TUNNEL_TOKEN`.
2. Create Access applications on your hostname: **Allow** your email on `/api` and `/docs`, and **Bypass** on `/api/public`.
3. Only then add the tunnel's public hostname, pointing at `http://api:8000`.
4. Set `CF_ACCESS_TEAM_DOMAIN` and `CF_ACCESS_AUD` in `.env`, and `API_URL` to `https://<hostname>` (the default is the live one). Add `https://<hostname>/api/connections/truelayer/callback` as a redirect URI in the TrueLayer Console.

```bash
docker compose --profile tunnel up -d
```

## Project layout

| Path | What's there |
| --- | --- |
| [app/](app/README.md) | The application, split by layer: routers, schemas, services, repositories, models, plus forecasting, portfolio maths and the TrueLayer, Trading 212 and market-data clients |
| [alembic/](docs/database/README.md#schema-migrations) | Database migrations |
| `tests/` | pytest suite; external services are faked with respx |
| `scripts/` | Downloading Chronos-2, the forecast backtest, the AI chat's login, and loading the goals |
| [docs/](docs/README.md) | Research, plans, the bank connection flow and the deployment architecture |

## Status

Built: bank and Trading 212 sync, the read API, both forecasts, the Docker image, Cloudflare Tunnel and Access, the public preview, CI, and automatic deploys to an Oracle Cloud VM with a Neon Postgres database. It's live behind the [PennyPinch page](https://leo-j-lai.dev/projects/pennypinch). The database is backed up every night, encrypted ([how to restore](deploy/README.md#restore)). Next: an uptime check.
