# Integrations

Code for calling external services from the backend.

| File | Purpose |
| --- | --- |
| `__init__.py` | Marks this directory as a Python package. |
| `truelayer.py` | Exchanges authorisation codes through HTTPX and validates the response with the `TrueLayerTokens` Pydantic model. |

The model holds access/refresh tokens and estimated access-token expiry. Tokens and the client secret are not returned to the frontend.
