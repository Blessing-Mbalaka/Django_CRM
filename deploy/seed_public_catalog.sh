#!/bin/sh
set -eu
umask 077
mode=${1:-preview}
case "$mode" in preview|apply) ;; *) echo 'Usage: sh seed_public_catalog.sh preview|apply'; exit 1;; esac
bundle_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
backend=sme-companion-backend-1
database=sme-companion-db-1
for container in "$backend" "$database"; do
    project=$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project"}}' "$container")
    [ "$project" = sme-companion ] || { echo 'Unexpected Docker project; stopping.'; exit 1; }
done
docker exec "$backend" python -c 'import django; django.setup(); from django.db import connection; assert connection.vendor == "postgresql", "Expected deployed PostgreSQL"; print("Target: SME Companion PostgreSQL")'
docker cp "$bundle_dir/transfer_public_catalog.py" "$backend:/tmp/transfer_public_catalog.py"
docker cp "$bundle_dir/sme-public-catalog.json" "$backend:/tmp/sme-public-catalog.json"
if [ "$mode" = preview ]; then
    docker exec -w /app "$backend" python /tmp/transfer_public_catalog.py import --file /tmp/sme-public-catalog.json
    exit 0
fi
backup_dir=/opt/sme-companion/deploy/private/catalog-backups
mkdir -p "$backup_dir"
chmod 700 "$backup_dir"
backup="$backup_dir/before-public-catalog-$(date -u +%Y%m%dT%H%M%SZ)-$$.dump"
docker exec "$database" sh -c 'exec pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$backup"
[ -s "$backup" ] || { echo 'Database backup is empty; stopping.'; exit 1; }
docker exec -i "$database" pg_restore --list < "$backup" >/dev/null
echo "Database backup saved: $backup"
docker exec -w /app "$backend" python /tmp/transfer_public_catalog.py import --file /tmp/sme-public-catalog.json --apply
