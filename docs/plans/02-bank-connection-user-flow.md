# Bank connection: full user flow

Updated: 2 November 2026. Scope: TrueLayer Data API v1, using the Live environment.

The browser navigates through TrueLayer and the bank. FastAPI receives the callback and exchanges the authorisation code directly with TrueLayer. Bank tokens stay on the backend.

## What exists today

| Part | Current state |
| --- | --- |
| Frontend Connect bank button | Planned; open `/connections/truelayer/start` directly for now |
| Start endpoint and state checks | Implemented in `app/routers/connections.py` |
| Callback and token exchange | Implemented; tested with simulated responses |
| Live first direct transactions | Previously confirmed manually through PowerShell; this does not prove the callback flow has been tested live |
| Token storage | One connection in process memory; restart/reload clears it |
| Accounts/transactions endpoints, refresh, database and sync | Planned |
| Cloudflare Tunnel and application login | Planned; keep this development server local until protection is implemented |

## 1. User clicks Connect bank

The frontend navigates the browser to:

```text
GET http://localhost:8000/connections/truelayer/start
```

Use a normal link or browser navigation, rather than fetching this endpoint as JSON. Bank selection is a browser journey.

## 2. Backend starts a connection attempt

FastAPI generates a random `state`, remembers its expiry in `app.state.truelayer_oauth_attempts`, and sets a matching HTTP-only browser cookie. The attempt lasts ten minutes, a timeout chosen by this app.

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

The callback checks that the returned state matches the cookie and an unexpired server-side entry. It removes that entry before the exchange, so a repeated callback is rejected.

It also handles cancelled approval, a missing code and missing configuration. The result clears the state cookie and includes `Cache-Control: no-store` and `Referrer-Policy: no-referrer`.

## 6. Backend exchanges the code for tokens

`app/integrations/truelayer.py` sends a form-encoded request directly to:

```text
POST https://auth.truelayer.com/connect/token
```

The form contains `grant_type=authorization_code`, the client ID and secret, the code and the same redirect URI. The browser does not make this request. Pydantic validates the response into `TrueLayerTokens`.

The code is single-use and expires after five minutes. This is separate from our ten-minute attempt timeout. [Token exchange documentation](https://docs.truelayer.com/docs/create-a-connection-v1#exchanging-a-code-for-an-access-token).

## 7. Backend stores tokens and confirms success

Currently, `app.state.truelayer_tokens` holds the result in memory. The callback returns a JSON success message, without tokens. A later frontend can return the user to a dashboard.

The latest successful connection replaces the previous one. Restarting the process loses both tokens and pending attempts. Persistent storage per bank connection is still needed.

## Connection sequence

```mermaid
sequenceDiagram
    actor User
    participant Browser as Frontend / browser
    participant API as FastAPI on laptop
    participant TL as TrueLayer
    participant Bank as Bank app / website
    User->>Browser: Click Connect bank
    Browser->>API: GET /connections/truelayer/start
    API->>API: Remember state and expiry
    API-->>Browser: 302 redirect + state cookie
    Browser->>TL: Open auth URL with state
    TL-->>Browser: Bank selection and consent
    Browser->>Bank: Authenticate and approve accounts
    Bank-->>Browser: Continue TrueLayer journey
    Browser->>TL: Complete journey
    TL-->>Browser: Redirect to callback with code + state
    Browser->>API: GET callback with code, state and cookie
    API->>API: Validate and consume attempt
    API->>TL: POST /connect/token with code and app credentials
    TL-->>API: Access token, expiry and refresh token
    API->>API: Validate and store tokens in memory
    API-->>Browser: Success JSON; clear state cookie
```

## 8. Frontend requests bank data — planned

The frontend will call our own accounts/transactions endpoints. FastAPI will use the stored access token in `Authorization: Bearer ...` when calling TrueLayer, then return application data to the frontend.

```mermaid
flowchart LR
    Browser[Frontend] -->|Request transactions| API[FastAPI]
    API -->|Bearer access token| TL[TrueLayer Data API]
    TL --> Bank[Bank connection]
    Bank --> TL
    TL --> API
    API -->|Save or update| DB[(Planned local database)]
    API -->|Transaction data only| Browser
```

## 9. Backend renews access — planned

Access tokens last about one hour; use the returned `expires_in`. With `offline_access`, the refresh token allows another token exchange without repeating bank approval. Save replacement tokens returned by a refresh. [Refresh documentation](https://docs.truelayer.com/docs/create-a-connection-v1#optional-renew-an-access-token-with-a-refresh-token).

For connection consent expiry, request `GET https://api.truelayer.com/data/v1/me` and inspect `consent_expires_at`; it is separate from access-token expiry. [Connection metadata](https://docs.truelayer.com/reference/getme).

Consent renewal requires an explicit user reconfirmation flow. TrueLayer's UK extension API decides whether further bank authentication is necessary; refreshing an access token alone does not renew consent. [Extend a connection](https://docs.truelayer.com/docs/extend-a-connection).

## Local setup and boundaries

- Register `http://localhost:8000/connections/truelayer/callback` in **TrueLayer Console > Live > Settings > Redirect URIs** and set the same value in `.env`.
- Start and finish on `localhost`; switching to `127.0.0.1` changes the cookie host. Restart after changing settings.
- `SecretStr` masks normal model output; it does not encrypt stored credentials. Persistent token protection is a later task.
- State validation protects the OAuth attempt; it does not authenticate the owner of the finance app. Application login is a separate planned control.
- Callback URLs contain a short-lived code. Before remote deployment, redact callback query strings from access logs and return the browser to a clean result URL. Those changes are not implemented yet.
- For remote use, an HTTPS Cloudflare Tunnel hostname will replace localhost. The tunnel forwards traffic to this backend; `.env` and Console must agree on the new callback URL.
