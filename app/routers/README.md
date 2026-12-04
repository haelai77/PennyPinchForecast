# Routers

Routers group related HTTP endpoints and are registered in `app/main.py`.

| File | Purpose |
| --- | --- |
| `__init__.py` | Marks this directory as a Python package. |
| `connections.py` | Starts TrueLayer authorisation, validates the returning callback and stores encrypted tokens in Postgres (one connection per bank). |
| `sync.py` | `POST /sync`: syncs every connected bank and returns one result per bank (`synced`, `reconnect_required`, `unavailable` or `failed`). |

`GET /connections/truelayer/start` redirects the browser to TrueLayer. `GET /connections/truelayer/callback` receives the code and state after bank approval.

The start endpoint redirects users to truelayer with a random state value in the url as a query parameter and stored as a cookie in the browser i.e. in the backend:

```
response.set_cookie(
    key="truelayer_oauth_state",
    value="abc123",
    max_age=600,
    httponly=True,
    samesite="lax",
)
```

Then the user, via truelayer followed by approving bank connection, obtains an Oauth 2.0 authourisation code via a query param passed back via the callback endpoint given to truelayer at the beginning. 'The authorisation code flow'.

The callback endpoint then triggers to backend to consume the oauth code + state query params and exchange it for an access token and a refresh token with truelayer.