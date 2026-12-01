# Core

Shared plumbing used by every other layer.

| File | Purpose |
| --- | --- |
| `config.py` | Typed settings from environment variables and the repo-root `.env`; `get_settings()` caches one instance. |
| `db.py` | Async SQLAlchemy engine (created on first use), session factory and the `get_session` FastAPI dependency. |
| `crypto.py` | Fernet `encrypt`/`decrypt` for secrets stored in the database (`TOKEN_ENCRYPTION_KEY`); `fernet_for()` validates a key. |
| `logging.py` | Filter that replaces the query string of the OAuth callback in uvicorn's access log, so codes and state are never logged. |
