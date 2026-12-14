# PennyPinchForcast

A personal finance tracker built with FastAPI. Bank connections through TrueLayer are stored in PostgreSQL with encrypted tokens; account sync, forecasting and the frontend are next.

| File / directory | Purpose |
| --- | --- |
| `pyproject.toml` | Project metadata, supported Python version and dependencies. |
| `uv.lock` | Exact dependency versions for repeatable installs. |
| `.env` | Local credentials and configuration; ignored by Git. |
| `.env.example` | Configuration template containing no credentials. |
| `.gitignore` | Excludes secrets, financial data and generated files. |
| [app/](app/README.md) | FastAPI application code. |
| [alembic/](docs/database/README.md#schema-migrations) | Database migrations. |
| `tests/` | Automated tests (pytest). |
| [docs/](docs/README.md) | Research, plans and the bank connection flow. |

## Run locally

Fill in `.env` using `.env.example` as a guide, then:

```bash
uv sync
docker compose up -d db
uv run alembic upgrade head
uv run python -m scripts.download_chronos   # optional: the Chronos-2 forecast line, ~480 MB
uv run fastapi dev app/main.py
```

Open [API docs](http://localhost:8000/docs) or the [health check](http://localhost:8000/health).

### Run with Docker

```bash
docker compose up -d --build
```

This runs the database and the API image (`Dockerfile`). The image holds the app, the migrations and the Chronos-2 model, which is downloaded and checked against its SHA-256 at build time. On start, the container upgrades the database to the latest migration, then serves on `127.0.0.1:8000`, as a non-root user. The image is about 900 MB, mostly the model (480 MB) and the Python packages (290 MB, with no PyTorch). It builds for `amd64` and `arm64` (`docker buildx build --platform linux/arm64 .`); both give identical forecasts.

### Put it online (Cloudflare Tunnel and Access)

The API has no login of its own; Cloudflare Access provides it. Every `/api` route checks the signed token Access adds to each request, once `CF_ACCESS_TEAM_DOMAIN` and `CF_ACCESS_AUD` are set. `/api/public/*` and `/health` stay open.

1. In Zero Trust, create a tunnel and put its token in `.env` as `TUNNEL_TOKEN`.
2. Create Access applications on your hostname: **Allow** your email on `/api` and `/docs`, and **Bypass** on `/api/public`.
3. Only then add the tunnel's public hostname, pointing at `http://api:8000`.
4. Set `CF_ACCESS_TEAM_DOMAIN` and `CF_ACCESS_AUD` in `.env`, and add `https://<hostname>/api/connections/truelayer/callback` as a redirect URI in the TrueLayer Console.

```bash
docker compose --profile tunnel up -d
```

Run the tests. Each run creates its own throwaway `pennypinch_test_<timestamp>_<random>` database on the local server, builds it with the Alembic migrations and drops it afterwards (leftovers from killed runs are removed after an hour); they refuse to run against a non-local server unless `ALLOW_REMOTE_TEST_DB=1`:

```bash
uv run pytest
```

Lint and format:

```bash
uv run ruff check .
```

```bash
uv run ruff format .
```

Remote deployment (phase E) is not set up yet.
