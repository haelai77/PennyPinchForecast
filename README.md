# PennyPinchForcast

A personal finance tracker built with FastAPI. TrueLayer connection endpoints are implemented; persistent storage, transaction endpoints and the frontend are next.

| File / directory | Purpose |
| --- | --- |
| `pyproject.toml` | Project metadata, supported Python version and dependencies. |
| `uv.lock` | Exact dependency versions for repeatable installs. |
| `.env` | Local credentials and configuration; ignored by Git. |
| `.env.example` | Configuration template containing no credentials. |
| `.gitignore` | Excludes secrets, financial data and generated files. |
| [app/](app/README.md) | FastAPI application code. |
| [docs/](docs/README.md) | Research, plans and the bank connection flow. |

## Run locally

```bash
uv sync
uv run fastapi dev app/main.py
```

Fill in `.env` using `.env.example` as a guide. Open [API docs](http://localhost:8000/docs) or the [health check](http://localhost:8000/health).

Tokens currently live in memory and disappear on restart. The server is for local development; application login and remote deployment are not implemented.
