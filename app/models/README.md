# Models

SQLAlchemy table definitions, one module per table. Importing `app.models` registers all of them, which Alembic needs for autogenerate.

| File | Table / purpose |
| --- | --- |
| `base.py` | `Base` (constraint naming convention: unique constraints are named after all their columns), `TimestampMixin` and the `Money` column type. |
| `enums.py` | `Provider` and `AccountKind`: the fixed values stored in string columns. |
| `oauth_attempt.py` | `oauth_attempts`: pending bank authorisations (hashed state). |
| `connection.py` | `connections`: one row per bank, with encrypted tokens. |
| `account.py` | `accounts`: accounts and cards under a connection. |
| `balance_snapshot.py` | `balance_snapshots`: balances over time. |
| `transaction.py` | `transactions`: money movements, unique per provider transaction ID. |
| `forecast_cache.py` | `forecast_cache`: the latest forecast per currency and length, with the data version it was computed from. |
| `goal_plan.py` | `goal_plans`: a year's goals, as JSON. |
| `goal_tick.py` | `goal_ticks`: one row per action and period ticked off. |

Adding a table: create a module here, import it in `__init__.py`, then autogenerate a migration (see [database docs](../../docs/database/README.md#schema-migrations)).
