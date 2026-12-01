# Application

The Python package containing the FastAPI backend. Each folder has one responsibility.

| File / directory | Purpose |
| --- | --- |
| `main.py` | `create_app()`: registers routers and error handlers (409 reconnect, 503 TrueLayer unavailable, 502 other TrueLayer errors), redacts OAuth codes from access logs, checks the encryption key at startup, closes the database pool on shutdown, exposes `/health`. |
| [core/](core/README.md) | Shared plumbing: settings, database engine and sessions, encryption. |
| [models/](models/README.md) | Database tables, one module per table. |
| [repositories/](repositories/README.md) | Reading and writing those tables. |
| [services/](services/README.md) | Rules that combine storage and external calls, e.g. keeping tokens fresh. |
| [integrations/](integrations/README.md) | Outgoing calls to external APIs (TrueLayer). |
| [routers/](routers/README.md) | Incoming HTTP endpoints. |

Dependency direction: **routers → services → repositories → models**, with routers and services calling **integrations** for external APIs. Everything may use **core**. Lower layers never import higher ones.

Transactions: repositories never commit. Services (or routers, for simple steps) decide when to commit, so several repository calls can succeed or fail together.
