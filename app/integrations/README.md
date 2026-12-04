# Integrations

Code for calling external services from the backend. Nothing here touches the database, cookies or settings: clients receive plain values and a shared `httpx.AsyncClient`.

| File / directory | Purpose |
| --- | --- |
| `truelayer/auth.py` | `TrueLayerAuthClient(http, client_id, client_secret, redirect_uri)`: `authorize_url(state)`, `exchange_code(code)`, `refresh(refresh_token)`. Built once at startup. Logs only redacted OAuth error fields. |
| `truelayer/data.py` | `TrueLayerDataClient(http, access_token)`: Data API calls for one connection. `me()` (which bank, consent expiry) for now; accounts and transactions come next. Cheap: create one per use. It never refreshes its token. |
| `truelayer/http.py` | `request_json()`: the one place requests are sent. Maps failures to TrueLayer errors and validates the JSON body into a pydantic model. |
| `truelayer/schemas.py` | Pydantic models for the TrueLayer responses the app reads, including `DataResults[T]`, the Data API's `results` envelope. |
| `truelayer/errors.py` | `TrueLayerUnavailable` (unreachable or 5xx: retry later), `TrueLayerRejected` (4xx, with the OAuth error code), `TrueLayerBadResponse` (unexpected shape). Callers never see raw `httpx` or pydantic errors. |
| `truelayer/__init__.py` | Re-exports the clients, models and errors, so callers import from `app.integrations.truelayer`. URLs stay in the submodules. |

## How the clients are wired

```mermaid
flowchart LR
    L[lifespan in main.py] -->|creates once| H[httpx.AsyncClient]
    L -->|creates once| A[TrueLayerAuthClient]
    H --> A
    R[routers] -->|Depends get_truelayer_auth / get_http_client| A
    S[services] -->|TrueLayerDataClient http, token| D[TrueLayerDataClient]
    H --> D
    A --> T[auth.truelayer.com]
    D --> API[api.truelayer.com/data/v1]
```

- **One HTTP client** for the whole app, created in the lifespan and closed at shutdown, so connections are pooled instead of opened per call.
- **The auth client** is handed out by `Depends(get_truelayer_auth)` (in `app/dependencies.py`); tests override that dependency.
- **Token refresh is not here.** `services/tokens.py` refreshes under a database row lock, then gives the data client a valid token.

Tokens and the client secret are never returned to the frontend.
