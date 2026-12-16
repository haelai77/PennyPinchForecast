# Integrations

Code for calling external services from the backend. Nothing here touches the database, cookies or settings: clients receive plain values and a shared `httpx.AsyncClient`.

| File / directory | Purpose |
| --- | --- |
| `truelayer/auth.py` | `TrueLayerAuthClient(http, client_id, client_secret, redirect_uri)`: `authorize_url(state)`, `exchange_code(code)`, `refresh(refresh_token)`. Built once at startup. Logs only redacted OAuth error fields. |
| `truelayer/data.py` | `TrueLayerDataClient(http, access_token)`: Data API calls for one connection: `me()` (which bank, consent expiry), `accounts()`, `balance(id)`, `transactions(id, since, until)` and `pending_transactions(id)` (empty when the bank answers 501). Cheap: create one per use. It never refreshes its token. |
| `truelayer/http.py` | `request_json()`: the one place requests are sent. Maps failures to TrueLayer errors (keeping the HTTP status) and validates the JSON body into a pydantic model. |
| `truelayer/schemas.py` | Pydantic models for the TrueLayer responses the app reads, including `DataResults[T]`, the Data API's `results` envelope. `TrueLayerTransaction.raw` keeps each item exactly as sent. |
| `truelayer/errors.py` | `TrueLayerUnavailable` (unreachable or 5xx: retry later), `TrueLayerRejected` (4xx, with the OAuth error code), `TrueLayerBadResponse` (unexpected shape). Callers never see raw `httpx` or pydantic errors. |
| `trading212/` | `Trading212Client(http, api_key, api_secret)`: `account_summary()`, `cash_movements()`, `orders()`, `dividends()` (each follows `nextPagePath` to the end) and `positions()`. HTTP Basic auth with your own read-only key. Errors: `Trading212Unavailable` (down, 5xx, 429), `Trading212Rejected` (401 wrong key, 403 missing permission). |
| `gemini/` | `GeminiClient(http, api_key, models).reply(instructions, steps, tools)`: streams one reply from Google's Interactions API, moving to the next model when one is out of free requests or hasn't started within 4 seconds. `store: false`, so the API doesn't keep the conversation. |
| `market_data/` | Free public market data, no keys: `daily_closes()` (Yahoo chart API; pence → pounds; split-adjusted closes turned back into traded prices), `gbp_rates()` (ECB rates via Frankfurter, units per £1), `yahoo_symbols()` (Trading 212 ticker + ISIN → Yahoo symbol via OpenFIGI, e.g. `FB_US_EQ` → `META`). Errors: `MarketDataError`. |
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

## How the two clients share a token

They never call each other. Services pass the token between them: in memory right after connecting, and through the encrypted `connections` row after that.

```mermaid
sequenceDiagram
    participant R as Router
    participant S as Service
    participant A as TrueLayerAuthClient
    participant D as TrueLayerDataClient
    participant DB as Postgres (connections)
    participant TL as TrueLayer

    Note over R,TL: Connect a bank (services/connections.py)
    R->>S: complete_connection(code, auth, http)
    S->>A: exchange_code(code)
    A->>TL: POST /connect/token
    TL-->>A: access + refresh token
    A-->>S: TrueLayerTokens (in memory)
    S->>D: TrueLayerDataClient(http, access_token)
    D->>TL: GET /data/v1/me
    TL-->>D: bank, consent expiry
    S->>DB: encrypt tokens, upsert row, commit
    S->>D: first sync: same steps as below, full history
    Note over S,TL: banks share more than 90 days only within 5 min of approval

    Note over R,TL: Sync (services/sync.py)
    R->>S: sync_all(auth, http)
    S->>DB: load connection
    S->>S: get_valid_access_token(connection, auth)
    alt expires within 2 minutes
        S->>DB: lock row (FOR NO KEY UPDATE)
        S->>A: refresh(refresh_token)
        A->>TL: POST /connect/token
        TL-->>A: new tokens
        S->>DB: save encrypted tokens, commit
    end
    S->>D: TrueLayerDataClient(http, access_token)
    D->>TL: GET accounts, balance, transactions, pending
    TL-->>D: results
    S->>DB: write everything in one transaction, commit
```

Tokens and the client secret are never returned to the frontend.
