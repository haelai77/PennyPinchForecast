# Deploy

How the API gets to the Oracle VM, and how its database is backed up.

| File | Does |
|---|---|
| [cloud-init.yaml](cloud-init.yaml) | Sets the VM up on first boot: Docker, the compose file and `deploy.sh` |
| [remote-deploy.sh](remote-deploy.sh) | Run by CI after a push to `main`: asks Oracle Run Command to run `deploy.sh` on the VM, and waits |
| [backup.sh](backup.sh) | Run nightly by the Backup workflow: an encrypted dump of the Neon database goes to the Oracle bucket |

GitHub signs in to Oracle as `github-deploy`, which can only send commands to the VM and add new files to the bucket. Its key is in the `production` environment, which only `main` can use. The VM has no open ports.

## Backups

Nightly at 03:17 UTC, or any time from **Actions → Backup → Run workflow**. Each is named by date and time, such as `2026-12-16-0317.dump.age`, and Oracle deletes it after 30 days. GitHub emails you if one fails. In a public repository it also pauses scheduled workflows after 60 days without activity.

Only the private key, `~/pennypinch-backup-key.txt`, can open a backup. Keep a copy in your password manager: without it, the backups are useless. The bank tokens inside are encrypted again with `TOKEN_ENCRYPTION_KEY`, so keep that too.

### Restore

1. Download the backup from the `pennypinch-backups` bucket in the Oracle console (Storage → Buckets).
2. Decrypt it: `age --decrypt -i ~/pennypinch-backup-key.txt -o backup.dump <file>.dump.age`
3. Load it into an **empty** database: `pg_restore --no-owner --no-privileges --exit-on-error -d "<its URL>" backup.dump`
4. Point `DATABASE_URL` at that database.

## AI chat

The chat stays off (503) until the VM's `.env` has both of these:

- `GEMINI_API_KEY`: a free key from <https://aistudio.google.com/api-keys>.
- `ANALYST_DATABASE_URL`: the read-only login. Once migration 0008 is live, run `uv run python -m scripts.create_analyst` on a PC with `DATABASE_URL` set to the live database, then copy the line it writes to `.env`.

Visitors get a chat too, without the bank data, if `VISITOR_REQUESTS_A_DAY` is above 0. Google's terms only allow that on a paid key in the UK and EU.

Backups leave logins out, so run the script again after a restore.
