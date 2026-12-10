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

The server is for local development; application login and remote deployment are not implemented.
