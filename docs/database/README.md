# Local PostgreSQL

Local setup: FastAPI runs in WSL and connects to the PostgreSQL container defined in `compose.yaml` through `localhost:5432`. A Docker named volume preserves database files across container recreation. The schema is managed with Alembic. Production uses Neon instead; see the [deployment plan](../plans/03-deployment-architecture.md).

## Files

| File | Purpose |
| --- | --- |
| `compose.yaml` (repo root) | Defines the database container, health check and persistent volume. |
| `.env.example` | Documents the database password and application connection URL. |
| `.env` | Holds your private values; ignored by Git. |

Keep Compose at the root for this small project. Use a `docker/` directory later if extra Dockerfiles, configuration or scripts justify it. No custom Dockerfile is needed to run the official PostgreSQL image.

## Compose file

```yaml
services:
  db:
    image: postgres:18
    environment:
      POSTGRES_USER: pennypinch
      POSTGRES_DB: pennypinch
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?Set POSTGRES_PASSWORD in .env}
    ports:
      - "127.0.0.1:5432:5432"
    volumes:
      - postgres_data:/var/lib/postgresql
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U pennypinch -d pennypinch"]
      interval: 5s
      timeout: 5s
      retries: 5

volumes:
  postgres_data:
```

- `services` defines the containers; `db` is our service name.
- `image` chooses the official PostgreSQL image and fixes its major version.
- `environment` passes initial database settings into the container. `${...:?message}` requires a nonempty value from the shell or `.env`.
- `ports` maps host port 5432 to container port 5432, bound to localhost.
- The service's `volumes` entry mounts persistent storage inside PostgreSQL. The bottom `volumes` section declares that named volume; Docker manages its location.
- `healthcheck` checks whether PostgreSQL is accepting connections.

PostgreSQL 18 uses the volume mount `/var/lib/postgresql`; older examples commonly use `/var/lib/postgresql/data`. Initial database variables take effect when the data directory is empty; editing `.env` later does not automatically change an existing database password.

## Local environment

Copy the database settings from `.env.example` into your existing `.env` without replacing your TrueLayer settings. Use the same password in both database settings. URL-encode special characters in the password inside `DATABASE_URL`.

`DATABASE_URL` is read by `app/core/db.py` and `alembic/env.py` (async SQLAlchemy with the Psycopg driver). If FastAPI is containerised later, its database host would be `db`, rather than `localhost`.

## Commands

```bash
docker compose config --quiet
docker compose up -d db
docker compose ps
docker compose logs db
docker compose exec db psql -U pennypinch -d pennypinch
```

## Schema

Defined in `app/models/` (one module per table); created by the migrations in `alembic/versions/`.

```mermaid
erDiagram
  connections ||--o{ accounts : has
  accounts ||--o{ transactions : has
  accounts ||--o{ balance_snapshots : has
  accounts ||--o{ portfolio_values : "has (investments)"
  connections {
    bigint id PK
    varchar provider UK "truelayer or trading212"
    varchar bank_id UK "ob-first-direct, ob-chase, trading212-ID"
    varchar bank_name "nullable"
    text access_token "Fernet-encrypted, null for trading212"
    text refresh_token "encrypted, nullable"
    timestamptz access_token_expires_at "null for trading212"
    timestamptz consent_expires_at "nullable"
    timestamptz last_synced_at "nullable"
  }
  accounts {
    bigint id PK
    bigint connection_id FK
    varchar provider_account_id UK "unique per connection"
    varchar kind "account, card or investment"
    varchar display_name
    varchar currency
  }
  transactions {
    bigint id PK
    bigint account_id FK
    varchar provider_transaction_id UK "unique per account"
    timestamptz booked_at
    numeric amount "19,4, negative = money out"
    varchar category "nullable"
    boolean is_pending
    jsonb raw "original provider payload"
  }
  balance_snapshots {
    bigint id PK
    bigint account_id FK "UK with as_of"
    numeric current "19,4, total value for investments"
    numeric available "19,4, free cash, nullable"
    timestamptz as_of "UK with account_id"
  }
  portfolio_values {
    bigint id PK
    bigint account_id FK "UK with day"
    date day "UK with account_id"
    numeric value "19,4, cash plus holdings that day"
    numeric cash "19,4"
  }
  oauth_attempts {
    varchar state_hash PK "SHA-256 of OAuth state"
    timestamptz expires_at
  }
  forecast_cache {
    varchar currency PK
    int days PK
    timestamptz data_version "newest connections.updated_at when computed"
    jsonb result "the GET /forecast response"
  }
```

Some columns are omitted for readability (timestamps, currency on child tables, descriptive fields). Deleting a connection cascades to its accounts, balances and transactions. `connections` has one row per bank (`provider` + `bank_id` is unique), so reconnecting a bank updates its row. Reconnecting with a second login at the same bank replaces the first (one login per bank). `portfolio_values` is derived: `POST /portfolio/rebuild` replaces an investment account's rows with one rebuilt value per day. `balance_snapshots` has one row per account and `as_of`, so syncing before the bank updates its balance adds nothing. `oauth_attempts` is standalone: each row is a pending bank authorisation, deleted when the callback uses it. `forecast_cache` is standalone too: a stored forecast is used only while its `data_version` still equals the newest `connections.updated_at`, which every sync bumps in the same transaction as its data.

## Schema migrations

```bash
uv run alembic upgrade head
uv run alembic check
uv run alembic revision --autogenerate -m "describe change"
```

`upgrade head` creates or updates the tables. `check` reports any difference between `app/models/` and the database. After changing models, autogenerate a revision and review it before committing.

`docker compose down` removes the container and network while preserving the named volume. `docker compose down -v` also deletes the volume and database contents. A volume provides persistence, not backups.

## References

- [Compose file layout](https://docs.docker.com/compose/intro/compose-application-model/)
- [Compose environment interpolation](https://docs.docker.com/compose/how-tos/environment-variables/variable-interpolation/)
- [Official PostgreSQL image and volume layout](https://hub.docker.com/_/postgres)
