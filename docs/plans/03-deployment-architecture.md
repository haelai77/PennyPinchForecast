# Deployment architecture

**Decided: 21 November 2026 · Budget: £0 ongoing · Status: planned, nothing deployed yet.**

The backend runs on an Oracle Always Free VM, and the database is Neon Postgres. The frontend is a page on the existing GitHub Pages portfolio. Cloudflare Tunnel exposes the API without opening inbound ports.

This replaces the laptop hosting described in [research/03-hosting-and-dns.md](../research/03-hosting-and-dns.md). The tunnel and identity-gate ideas from that document still apply.

## Status after phase D (14 December 2026)

- **Built and running locally:** the API image, the `tunnel` service and a Cloudflare Access application on `pennypinch.leo-j-lai.dev`. All of `/api` needs an Access login, and the API also verifies Access's signed token (`app/core/access.py`). One public path override, `/api/public/*`, serves the forecast preview.
- **Demo mode was dropped.** Logged-out visitors get `/api/public/forecast-preview`: the real forecast's shape on a 0–1 scale, with no amounts.
- **Order from here:** frontend (a new page in the portfolio site, built against the local API with no tunnel), then CI, then this deployment.
- **Open question for deploy:** the portfolio page and the API are on different origins. Logged-in calls need the Access cookie sent cross-origin (`credentials: "include"`), CORS for the portfolio origin on both Access and the API, and a SameSite setting that allows it. If the portfolio is served from `leo-j-lai.dev`, the two are the same *site*, which keeps SameSite Lax workable. Decide when deploying.

## Architecture

```mermaid
flowchart TB
    Browser[Visitor's browser] -->|loads page| Pages[GitHub Pages<br/>static portfolio site]
    Browser -->|API calls, HTTPS| CF[Cloudflare edge<br/>api.yourdomain + Access]

    subgraph VM[Oracle A1 VM - Always Free]
        Tunnel[cloudflared<br/>outbound tunnel] --> API[FastAPI<br/>Docker, arm64]
    end

    CF -->|tunnel| Tunnel
    API -->|SQL over TLS| Neon[(Neon Postgres<br/>London region)]
    API -->|OAuth + data API| TL[TrueLayer]
    Actions[GitHub Actions<br/>nightly cron] -->|pg_dump| Neon
    Actions -->|age-encrypted dump| R2[(Cloudflare R2<br/>backups)]
```

`api.yourdomain` is a placeholder; the real hostname is still to be chosen.

## Components

| Component | Service | Free allowance | Role |
| --- | --- | --- | --- |
| Frontend | GitHub Pages (existing portfolio) | Free | Static page that calls the API with `fetch` |
| Public entry point | Cloudflare (DNS, Tunnel, Access) | Free | HTTPS, hides the VM's IP, gates private routes |
| Backend | Oracle A1 Flex VM, 1 OCPU / 6 GB, ~50 GB boot volume | Always Free | Runs `cloudflared` and the FastAPI container |
| Database | Neon Postgres, AWS London region | 1 GB per project, 100 CU-hours per month | All application state, including TrueLayer tokens |
| Backups | GitHub Actions (private repo) + Cloudflare R2 | 2,000 Actions minutes per month; 10 GB R2 | Nightly encrypted `pg_dump` |
| Image registry | GitHub Container Registry (ghcr.io) | Free | Prebuilt `linux/arm64` image pulled by the VM |
| Infrastructure as code | Terraform: `oracle/oci`, `neondatabase/neon` (beta, pin exact version), `cloudflare/cloudflare` | Free | Rebuild everything with `terraform apply` |

## Interactions

| # | Flow | Path |
|---|---|---|
| 1 | Page load | Browser → GitHub Pages |
| 2 | API request | Browser → Cloudflare edge → tunnel → `cloudflared` → FastAPI → Neon |
| 3 | Bank connection | Browser → FastAPI `/api/connections/truelayer/start` → TrueLayer and bank → browser redirect to `yourdomain/api/connections/truelayer/callback` → FastAPI exchanges the code with TrueLayer → tokens stored encrypted in Neon |
| 4 | Data sync | FastAPI → TrueLayer → Neon |
| 5 | Nightly backup | GitHub Actions → `pg_dump` from Neon → `age` encryption → R2 |

The tunnel is opened outbound by `cloudflared`, so the VM accepts no inbound traffic and its IP never appears in DNS. A rebuilt VM reconnects with the same tunnel token, so DNS does not need to change.

## Public demo versus private data

The portfolio page is public; real bank data is not.

| Route | Data | Access |
| --- | --- | --- |
| Demo endpoints | Neon `demo` branch with synthetic or sandbox data | Public, CORS allows the portfolio origin |
| Private endpoints (`/api/*`: connections, real accounts, forecasts) | Neon main branch | Cloudflare Access policy on `/api`, plus the app verifying Access's signed token (`app/core/access.py`) |
| `/api/public/forecast-preview` | the forecast's shape on a 0–1 scale, no amounts | Public (Access Bypass) |

A hidden URL is not access control. Every private endpoint must check authentication even behind Access.

## Why these choices

- **Oracle for compute:** the only free option found that runs always-on rather than sleeping when idle. 6 GB of RAM far exceeds what FastAPI needs.
- **Neon for data:** a stopped or reclaimed VM does not take the data with it. It is standard Postgres, so SQLAlchemy, Alembic and psycopg work unchanged. Neon does not pause free projects; compute scales to zero after 5 minutes and resumes on the next query.
- **Cloudflare Tunnel:** no open ports, no iptables or security-list changes for HTTP, and the VM's IP can change without DNS updates.
- **R2 for backups:** a different company from Oracle and Neon, so a single account problem cannot remove both data and backups.

## Known risks

| Risk | Evidence | Mitigation |
| --- | --- | --- |
| Oracle reclaims the idle VM | Oracle documents reclamation when 95th-percentile CPU, network and memory (A1 only) are all below 20% for 7 days. Users reported instances stopped in 2023, some of which were not idle. | Store no state on the VM; uptime monitor on `/health`; rebuild with Terraform and cloud-init |
| No A1 capacity to create or restart the VM | Common "Out of host capacity" errors in busy regions | Retry; the data is in Neon either way |
| Neon deletes a free project inactive for 90 days | Rule in effect since 5 October 2026; Neon states it under the Azure regions notice, and its scope is unclear | Use an AWS region; the nightly backup queries the database daily; deleted projects can be recovered for 7 days |
| Neon cold start | Compute scales to zero when idle | Acceptable for a portfolio; the first request is slightly slower |
| Bank data held by third parties | Neon, Cloudflare and TrueLayer are all in the trust boundary | Encrypt tokens at rest; encrypt backups with `age`; keep the private key off servers |
| Free-tier terms change | All allowances are provider-controlled | Re-check limits before relying on them; backups are portable `pg_dump` files |

## Implementation steps

1. **Persist state.** Move `truelayer_tokens` and `truelayer_oauth_attempts` from `app.state` into Postgres, with tokens encrypted. Add a `DATABASE_URL` setting and the first Alembic migration.
2. **Containerise.** Write `docker/api/Dockerfile`, build for `linux/arm64`, and push to ghcr.io. Keep the Compose `db` service for local development only.
3. **Add a demo mode** with synthetic data on the Neon `demo` branch, and CORS for the portfolio origin.
4. **Write the Terraform configuration:** OCI network and A1 instance with cloud-init (Docker, `cloudflared`, pull and run the image); Neon project and branches; Cloudflare tunnel, DNS record and Access policy. Keep `*.tfstate` out of Git; it contains credentials.
5. **Set up backups:** R2 bucket with a 30-day lifecycle rule, an `age` key pair, and the GitHub Actions nightly workflow. Test a restore once.
6. **Add monitoring:** a free uptime check on `/health`.
7. **Connect the frontend:** add the portfolio page that calls the demo endpoints.

## Backup workflow

`.github/workflows/backup.yml`, in a private repository:

```yaml
name: nightly-backup
on:
  schedule: [{ cron: "0 3 * * *" }]
  workflow_dispatch:

jobs:
  backup:
    runs-on: ubuntu-latest
    steps:
      - run: sudo apt-get update && sudo apt-get install -y age rclone
      - run: |
          docker run --rm postgres:18 pg_dump "$DATABASE_URL" --format=custom \
            | age -r "$BACKUP_PUBLIC_KEY" \
            | rclone rcat ":s3:pennypinch-backups/postgres/$(date -u +%F).dump.age"
        env:
          DATABASE_URL: ${{ secrets.DATABASE_URL }}
          BACKUP_PUBLIC_KEY: ${{ secrets.BACKUP_PUBLIC_KEY }}
          RCLONE_S3_PROVIDER: Cloudflare
          RCLONE_S3_ACCESS_KEY_ID: ${{ secrets.R2_ACCESS_KEY_ID }}
          RCLONE_S3_SECRET_ACCESS_KEY: ${{ secrets.R2_SECRET_ACCESS_KEY }}
          RCLONE_S3_ENDPOINT: https://<account-id>.r2.cloudflarestorage.com
```

Restore from a laptop that holds the private key:

```bash
rclone cat r2:pennypinch-backups/postgres/<file>.dump.age | age -d -i ~/backup-key.txt | pg_restore --clean --no-owner -d "$LOCAL_DATABASE_URL"
```

## Sources

- [Oracle – Always Free resources](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm)
- [Oracle forum – Reclamation of idle compute instances](https://community.oracle.com/customerconnect/discussion/671904/reclamation-of-idle-compute-instances)
- [Neon – Free plan limits and quotas](https://neon.com/faqs/free-plan-limits-and-quotas)
- [Neon – Does Neon pause inactive projects?](https://neon.com/faqs/does-neon-pause-inactive-projects)
- [Neon – Azure regions deprecation](https://neon.com/docs/import/azure-regions-deprecation)
- [Neon – Manage Neon with Terraform](https://neon.com/docs/reference/terraform)
