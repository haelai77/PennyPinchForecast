# Application

The Python package containing the FastAPI backend.

| File / directory | Purpose |
| --- | --- |
| `__init__.py` | Marks this directory as a Python package. |
| `main.py` | Creates FastAPI, registers routers, initialises temporary OAuth/token storage, closes the database pool on shutdown and exposes `/health`. |
| `app_settings.py` | Loads typed settings from environment variables and `.env`; caches the settings instance. |
| `db.py` | Async SQLAlchemy engine, session factory and the `get_session` FastAPI dependency. |
| `models.py` | Database tables: OAuth attempts, connections, accounts, balance snapshots and transactions. |
| [routers/](routers/README.md) | Incoming HTTP endpoints. |
| [integrations/](integrations/README.md) | Outgoing calls to external APIs. |

Request flow: **router → integration → external API**. Settings provide configuration to those components.
