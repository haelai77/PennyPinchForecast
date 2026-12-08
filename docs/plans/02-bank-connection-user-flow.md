# Bank connection: full user flow

Updated: 22 November 2026. Scope: TrueLayer Data API v1, using the Live environment.

The browser navigates through TrueLayer and the bank. FastAPI receives the callback and exchanges the authorisation code directly with TrueLayer. Bank tokens stay on the backend.

## What exists today

| Part | Current state |
| --- | --- |
| Frontend Connect bank button | Planned; open `/connections/truelayer/start` directly for now |
| Start endpoint and state checks | Implemented in `app/routers/connections.py` |
| Callback and token exchange | Implemented; covered by automated tests in `tests/` |
| Live first direct transactions | Previously confirmed manually through PowerShell; this does not prove the callback flow has been tested live |
| OAuth attempts and token storage | In Postgres: hashed state in `oauth_attempts`; Fernet-encrypted tokens in `connections`, one row per bank. Survives restarts |
| Token refresh | Implemented in `app/services/tokens.py`; used by sync |
| Sync (`POST /sync`) | Implemented in `app/services/sync.py`: accounts, balances, booked and pending transactions |
| Read endpoints | `GET /accounts`, `GET /transactions` (filters, cursor paging), `GET /summary` |
| Cloudflare Tunnel and application login | Planned; keep this development server local until protection is implemented |

## 1. User clicks Connect bank

The frontend navigates the browser to:

```text
GET http://localhost:8000/connections/truelayer/start?bank=ob-first-direct   (or ?bank=ob-chase)
```

Use a normal link or browser navigation, rather than fetching this endpoint as JSON. Bank selection is a browser journey.

## 2. Backend starts a connection attempt

FastAPI generates a random `state`, saves its SHA-256 hash and expiry in the `oauth_attempts` table, and sets a matching HTTP-only browser cookie. The attempt lasts ten minutes, a timeout chosen by this app.

It responds with a `302` redirect to `https://auth.truelayer.com/`, including:

| Parameter | Purpose |
| --- | --- |
| `response_type=code` | Request an authorisation code |
| `client_id` | Identify the Live application |
| `redirect_uri` | Choose the callback destination |
| `scope` | Request `accounts balance transactions offline_access` |
| `state` | Match the returning browser to this attempt |

The client secret is not included. TrueLayer documents that it returns `state` on the redirect. [Auth-link specification](https://docs.truelayer.com/docs/generate-an-auth-link).

## 3. User chooses a bank and approves access

TrueLayer presents bank selection and consent. The user completes authentication and account selection through their bank, potentially switching to its mobile app.

Bank login credentials are entered in the bank journey, not into PennyPinchForcast.

## 4. Browser returns to the callback

After approval, TrueLayer redirects the browser to the configured callback with `code` and `state`:

```text
http://localhost:8000/connections/truelayer/callback?code=EXAMPLE&state=EXAMPLE
```

This initial OAuth callback is a browser request to FastAPI, not a background bank-data push. TrueLayer's Console redirect page was the manual testing destination; the local callback replaces it.

## 5. Backend validates the attempt

The callback checks that the returned state matches the cookie and an unexpired row in `oauth_attempts`. It deletes that row in one statement (`DELETE … RETURNING`) before the exchange, so a repeated or concurrent callback is rejected.

It also handles cancelled approval, a missing code and missing configuration. The result clears the state cookie and includes `Cache-Control: no-store` and `Referrer-Policy: no-referrer`.

## 6. Backend exchanges the code for tokens

`app/integrations/truelayer/auth.py` sends a form-encoded request directly to:

```text
POST https://auth.truelayer.com/connect/token
```

The form contains `grant_type=authorization_code`, the client ID and secret, the code and the same redirect URI. The browser does not make this request. Pydantic validates the response into `TrueLayerTokens`.

The code is single-use and expires after five minutes. This is separate from our ten-minute attempt timeout. [Token exchange documentation](https://docs.truelayer.com/docs/create-a-connection-v1#exchanging-a-code-for-an-access-token).

## 7. Backend stores tokens and confirms success

FastAPI calls `GET https://api.truelayer.com/data/v1/me` with the new access token to learn which bank it belongs to and when consent expires. It then encrypts both tokens with Fernet (`TOKEN_ENCRYPTION_KEY`) and upserts one `connections` row per bank: reconnecting the same bank replaces its tokens, while a second bank gets its own row.

It then runs the first sync straight away, asking for full history: banks only share more than 90 days within five minutes of the user approving access. Later syncs read at most the last 89 days. If the import fails, the connection is still saved and `POST /sync` can retry.

The callback returns a JSON success message naming the bank and how many transactions were imported, without tokens. A later frontend can return the user to a dashboard.

## Connection sequence

```mermaid
sequenceDiagram
    actor User
    participant Browser as Frontend / browser
    participant API as FastAPI
    participant TL as TrueLayer
    participant Bank as Bank app / website
    User->>Browser: Click Connect bank
    Browser->>API: GET /connections/truelayer/start
    API->>API: Remember state and expiry
    Note over API: Insert SHA-256 of state into oauth_attempts
    API-->>Browser: 302 redirect + state cookie
    Browser->>TL: Open auth URL with state
    TL-->>Browser: Bank selection and consent
    Browser->>Bank: Authenticate and approve accounts
    Bank-->>Browser: Continue TrueLayer journey
    Browser->>TL: Complete journey
    TL-->>Browser: Redirect to callback with code + state
    Browser->>API: GET callback with code, state and cookie
    API->>API: Validate and consume attempt
    Note over API: DELETE … RETURNING from oauth_attempts
    API->>TL: POST /connect/token with code and app credentials
    TL-->>API: Access token, expiry and refresh token
    API->>TL: GET /data/v1/me (which bank, consent expiry)
    TL-->>API: Bank ID, name and consent_expires_at
    API->>API: Encrypt tokens, upsert connections row for this bank
    API->>TL: First sync with full history (within 5 min of approval)
    API-->>Browser: Success JSON, clear state cookie
```

State and tokens live in Postgres, so restarts no longer lose them. See the [database schema](../database/README.md#schema).

## Owner authentication — planned

The flow above authorises the **app** to read bank data. It does not check who is using the app: today anyone who can reach `/connections/truelayer/start` could connect their own bank and replace the stored tokens. That is acceptable only while the server is bound to localhost.

Before deployment, private routes get two layers ([deployment plan](03-deployment-architecture.md)):

```mermaid
sequenceDiagram
    participant Browser
    participant CF as Cloudflare Access
    participant API as FastAPI (private routes)
    Browser->>CF: Request private route
    CF-->>Browser: Sign-in (e.g. one-time email code)
    Browser->>CF: Signed in as owner
    CF->>API: Forward request + Cf-Access-Jwt-Assertion header
    API->>API: Verify JWT signature, audience and owner email
    API-->>Browser: Financial data (or 403 if verification fails)
```

1. **Cloudflare Access** allows only the owner's identity through to private paths, at Cloudflare's edge.
2. **The app verifies the Access token** on every private request, so traffic that bypasses Cloudflare still gets nothing. Public demo routes skip both layers.

## 8. Frontend requests bank data — planned

The frontend will call our own accounts/transactions endpoints. FastAPI will use the stored access token in `Authorization: Bearer ...` when calling TrueLayer, then return application data to the frontend.

```mermaid
flowchart LR
    Browser[Frontend] -->|Request transactions| API[FastAPI]
    API -->|Bearer access token| TL[TrueLayer Data API]
    TL --> Bank[Bank connection]
    Bank --> TL
    TL --> API
    API -->|Save or update| DB[(Postgres)]
    API -->|Transaction data only| Browser
```

### How sync handles the tricky parts (implemented)

- Pending transactions: TrueLayer does not promise a pending transaction keeps its ID once it is booked. Sync replaces an account's `is_pending` rows every time and upserts only booked rows by ID, so the forecast never counts spending twice.
- Data API 401/403 responses become `ReconnectRequired`, so revoked consent shows "reconnect" rather than an error.
- `get_valid_access_token()` runs before the sync touches the connection row, because a refresh needs that row's lock.
- A gap is a reconnect: if the last successful sync is older than the 89-day window can reach (minus the 7-day overlap), sync returns `reconnect_required` instead of silently missing transactions. Reconnecting reopens the five-minute window, and its first sync imports full history. Refreshing the token does not: it involves no bank login.

## 9. Backend renews access

Access tokens last about one hour; use the returned `expires_in`. With `offline_access`, the refresh token allows another token exchange without repeating bank approval. `get_valid_access_token()` in `app/services/tokens.py` refreshes when fewer than two minutes remain, saves the new encrypted tokens, and keeps the old refresh token if TrueLayer does not return a new one. Without a refresh token it raises `ReconnectRequired`. [Refresh documentation](https://docs.truelayer.com/docs/create-a-connection-v1#optional-renew-an-access-token-with-a-refresh-token).

Consent expiry comes from `GET https://api.truelayer.com/data/v1/me` (`consent_expires_at`, stored on the connection); it is separate from access-token expiry. [Connection metadata](https://docs.truelayer.com/reference/getme).

Consent renewal requires an explicit user reconfirmation flow. TrueLayer's UK extension API decides whether further bank authentication is necessary; refreshing an access token alone does not renew consent. [Extend a connection](https://docs.truelayer.com/docs/extend-a-connection).

## Local setup and boundaries

- Register `http://localhost:8000/connections/truelayer/callback` in **TrueLayer Console > Live > Settings > Redirect URIs** and set the same value in `.env`.
- Start and finish on `localhost`; switching to `127.0.0.1` changes the cookie host. Restart after changing settings.
- `SecretStr` masks values in logs and output. Stored tokens are encrypted separately with Fernet; losing `TOKEN_ENCRYPTION_KEY` means reconnecting each bank.
- State validation protects the OAuth attempt; it does not authenticate the owner of the finance app. Application login is a separate planned control.
- Callback URLs contain a short-lived code. Before remote deployment, redact callback query strings from access logs and return the browser to a clean result URL. Those changes are not implemented yet.
- For remote use, an HTTPS Cloudflare Tunnel hostname will replace localhost. The tunnel forwards traffic to this backend; `.env` and Console must agree on the new callback URL.
