#!/bin/bash
# Backs the database up: dump, encrypt, add to the Oracle bucket (which deletes it after 30 days).
# Needs DATABASE_URL, docker, age, and the oci CLI signed in. How to restore: deploy/README.md.
set -euo pipefail
: "${DATABASE_URL:?}"
# Anyone may know this half of the key: it only encrypts. The other half stays off GitHub.
PUBLIC_KEY=age1g45nzgjk9l3p0gzmg6zcgly2z2294erukjgdpf9aajcevq0r0ehqwrk3pz

file="$(date -u +%F-%H%M).dump.age"
docker run --rm --env DATABASE_URL postgres:18 \
  sh -c 'pg_dump "$DATABASE_URL" --format=custom --no-owner --no-privileges' |
  age --recipient "$PUBLIC_KEY" > "$file"
oci os object put --bucket-name pennypinch-backups --file "$file" --no-overwrite > /dev/null
echo "Saved $file ($(du -h "$file" | cut -f1))"
