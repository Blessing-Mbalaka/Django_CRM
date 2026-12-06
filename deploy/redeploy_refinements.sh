#!/bin/sh
set -eu
cd /opt/sme-companion
compose() { docker compose --env-file .env.production -f compose.production.yaml "$@"; }

if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  echo 'Tracked VPS files have local changes. Review them before deployment; nothing was overwritten.'
  exit 1
fi
git fetch origin main
git merge --ff-only origin/main
if [ -n "${EXPECTED_COMMIT:-}" ] && [ "$(git rev-parse HEAD)" != "$EXPECTED_COMMIT" ]; then
  echo 'The fetched revision does not match EXPECTED_COMMIT. Nothing was deployed.'
  exit 1
fi
umask 077
mkdir -p deploy/private/backups
backup="deploy/private/backups/before-crm-refinements-$(date -u +%Y%m%dT%H%M%SZ).dump"
compose exec -T db sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' > "$backup"
test -s "$backup"
compose exec -T db pg_restore --list < "$backup" > /dev/null
echo "Validated PostgreSQL backup: $backup"

sh deploy/start.sh
compose exec -T backend python manage.py migrate --check
compose exec -T backend python manage.py check_email_delivery
compose exec -T backend python manage.py check_smtp_connection
curl --fail --silent --show-error --output /dev/null https://tdfsd.co.za/healthz/
echo 'Deployment, migrations, SMTP authentication and HTTPS health checks passed.'
echo 'Request one real password reset and confirm inbox receipt and its company branding.'
