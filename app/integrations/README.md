# Integrations

Code for calling external services from the backend. Nothing here touches the database.

| File / directory | Purpose |
| --- | --- |
| `truelayer/auth.py` | Auth server: builds the authorisation link, exchanges codes and refreshes tokens with app credentials. Logs only redacted OAuth error fields. |
| `truelayer/data.py` | Data API calls with a user's access token: `/data/v1/me` (which bank, consent expiry). Account and transaction calls go here next. |
| `truelayer/schemas.py` | Pydantic models for the TrueLayer responses the app reads. |
| `truelayer/errors.py` | `TrueLayerUnavailable` (retry later), `TrueLayerRejected` (4xx, with the OAuth error code), `TrueLayerBadResponse` (unexpected shape). Callers never see raw `httpx` errors. |
| `truelayer/http.py` | Shared timeout and HTTP client factory. |
| `truelayer/__init__.py` | Re-exports the public functions, models and errors, so callers import from `app.integrations.truelayer`. URLs stay in the submodules. |

Tokens and the client secret are never returned to the frontend.
