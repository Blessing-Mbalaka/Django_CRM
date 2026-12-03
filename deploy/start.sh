#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
exec 9>.deploy.lock
flock -n 9 || { echo 'Another deployment is running.'; exit 1; }
compose() { docker compose --env-file .env.production -f compose.production.yaml "$@"; }
compose config --quiet
# Docker can publish via NAT without a listening docker-proxy process, so check
# both host sockets and Docker bindings. Reuse this app's port on updates.
command -v ss >/dev/null 2>&1 || { echo 'Install iproute2 so host ports can be checked.'; exit 1; }
port=$(compose config --environment | sed -n 's/^APP_BIND_PORT=//p')
port=${port:-8087}
case "$port" in *[!0-9]*|'') echo 'APP_BIND_PORT must be a TCP port number.'; exit 1;; esac
[ "$port" -ge 1024 ] && [ "$port" -le 65535 ] || { echo 'APP_BIND_PORT must be between 1024 and 65535.'; exit 1; }
existing=$(compose port web 80 2>/dev/null || true)
docker_ports=$(docker ps --format '{{.Ports}}')
listeners=$(ss -H -ltn)
while [ "$existing" != "127.0.0.1:$port" ]; do
  if printf '%s\n' "$docker_ports" | grep -Eq ":${port}->" ||
     printf '%s\n' "$listeners" | awk '{print $4}' | grep -Eq ":${port}$"; then
    port=$((port + 1))
    [ "$port" -le 65535 ] || { echo 'No free host port found.'; exit 1; }
  else
    break
  fi
done
export APP_BIND_PORT="$port"
echo "SME Companion entry point: 127.0.0.1:$APP_BIND_PORT (use this upstream in the HTTPS proxy)."
compose build
compose up -d db garage
compose run --rm release
compose run --rm --no-deps backend python manage.py setup_mentor_matching
if [ "${LOCAL_AI:-0}" = '1' ]; then
  compose --profile local-ai up -d ollama
  attempt=0
  until compose exec -T ollama ollama list >/dev/null 2>&1; do
    attempt=$((attempt+1))
    [ "$attempt" -lt 30 ] || { echo 'Ollama did not become ready.'; exit 1; }
    sleep 2
  done
  compose exec -T ollama ollama pull tinyllama:latest
fi
compose up -d backend ai-worker email-worker web
compose ps
echo "SME Companion entry point: 127.0.0.1:$APP_BIND_PORT"
