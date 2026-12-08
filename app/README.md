# Application

The Python package containing the FastAPI backend. Each folder has one responsibility.

| File / directory | Purpose |
| --- | --- |
| `main.py` | `create_app()`: registers routers and error handlers (409 reconnect, 503 TrueLayer unavailable, 502 other TrueLayer errors), redacts OAuth codes from access logs, checks the encryption key at startup, creates the shared HTTP and TrueLayer auth clients, closes them and the database pool on shutdown, exposes `/health`. |
| `dependencies.py` | Objects made once at startup (HTTP client, TrueLayer auth client) and the `Depends` functions that hand them to endpoints, so tests can override them. |
| [core/](core/README.md) | Shared plumbing: settings, database engine and sessions, encryption. |
| [models/](models/README.md) | Database tables, one module per table. |
| [repositories/](repositories/README.md) | Reading and writing those tables. |
| [services/](services/README.md) | Rules that combine storage and external calls, e.g. keeping tokens fresh. |
| [schemas/](schemas/README.md) | Response models: the JSON shapes endpoints return. |
| [forecasting/](forecasting/README.md) | Forecast maths: daily balances, recurring payments, the baseline. No database or HTTP. |
| [portfolio/](portfolio/README.md) | Portfolio maths: replay trades into daily holdings, value them in pounds. No database or HTTP. |
| [integrations/](integrations/README.md) | Outgoing calls to external APIs (TrueLayer). |
| [routers/](routers/README.md) | Incoming HTTP endpoints. |

Dependency direction: **routers → services → repositories → models**, with routers and services calling **integrations** for external APIs. Everything may use **core**. Lower layers never import higher ones.

Transactions: repositories never commit. Services (or routers, for simple steps) decide when to commit, so several repository calls can succeed or fail together.
