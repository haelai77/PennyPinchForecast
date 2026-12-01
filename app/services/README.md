# Services

Steps that combine repositories and integrations, and own their transactions.

| File | Purpose |
| --- | --- |
| `connections.py` | `complete_connection()`: exchange an authorisation code, look up which bank it is for, encrypt the tokens and save the connection. Returns a `ConnectedBank` summary. |
| `tokens.py` | `encrypt_tokens()` for storage, and `get_valid_access_token()`: when fewer than two minutes remain, refreshes in **its own short transaction** under a `FOR NO KEY UPDATE` row lock (10 s lock timeout), so the caller's session is never committed or rolled back. Raises `ReconnectRequired` when TrueLayer refuses (`invalid_grant`/401); lets other TrueLayer errors through. Call it before updating the connection row yourself. |
