# Core

Shared plumbing used by every other layer.

| File | Purpose |
| --- | --- |
| `config.py` | Typed settings from environment variables and the repo-root `.env`; `get_settings()` caches one instance. |
| `db.py` | Async SQLAlchemy engine (created on first use), session factory and the `get_session` FastAPI dependency. |
| `crypto.py` | Fernet `encrypt`/`decrypt` for secrets stored in the database (`TOKEN_ENCRYPTION_KEY`); `fernet_for()` validates a key. |
| `access.py` | Cloudflare Access check on `/api`: verifies the `Cf-Access-Jwt-Assertion` token's signature (Cloudflare's published keys, RS256 only), expiry, issuer (our team) and audience (our application); 403 otherwise. Off while `CF_ACCESS_TEAM_DOMAIN` and `CF_ACCESS_AUD` are both empty. The key lookup is its own dependency (`get_key_lookup`), so tests override it with a key of their own instead of reaching Cloudflare. `require_own_site` refuses a request sent from another website's page, on everything behind the login. |
| `logging.py` | Filter that replaces the query string of the OAuth callback in uvicorn's access log, so codes and state are never logged. |
