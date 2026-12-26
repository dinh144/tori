#!/usr/bin/env bash
# One API, database and preview per Playwright worker, so parallel tests never share data.
# Worker i uses API port TORI_E2E_API_PORT+i and preview port TORI_E2E_PREVIEW_PORT+i.
set -euo pipefail
cd "$(dirname "$0")/.."

workers=$TORI_E2E_WORKERS
databases=()
if [[ -n "${TORI_E2E_DATABASE_URL:-}" ]]; then
  # A given server gets one fresh database per worker, named after the given one plus _<worker>.
  urls=$(cd ../backend && uv run --locked python - "$TORI_E2E_DATABASE_URL" "$workers" <<'PY'
import sys

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url

url = make_url(sys.argv[1])
with create_engine(url, isolation_level="AUTOCOMMIT").connect() as connection:
    for index in range(int(sys.argv[2])):
        name = f"{url.database}_{index}"
        connection.exec_driver_sql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        connection.exec_driver_sql(f'CREATE DATABASE "{name}"')
        print(url.set(database=name).render_as_string(hide_password=False))
PY
  )
  mapfile -t databases <<<"$urls"
fi

for ((index = 0; index < workers; index++)); do
  api_port=$((TORI_E2E_API_PORT + index))
  preview_port=$((TORI_E2E_PREVIEW_PORT + index))
  # Without a database URL, start-api.sh starts its own Postgres container.
  TORI_E2E_DATABASE_URL="${databases[index]:-}" APP_ORIGIN="http://127.0.0.1:$preview_port" \
    TORI_E2E_API_PORT=$api_port bash e2e/start-api.sh &
  # Vite allows one preview per project unless the lock is bypassed.
  TORI_API_ORIGIN="http://127.0.0.1:$api_port" \
    pnpm exec vite preview --host 127.0.0.1 --port "$preview_port" --strictPort --bypass-lock &
done

for ((index = 0; index < workers; index++)); do
  until curl -sf "http://127.0.0.1:$((TORI_E2E_API_PORT + index))/api/health" >/dev/null \
    && curl -sf "http://127.0.0.1:$((TORI_E2E_PREVIEW_PORT + index))" >/dev/null; do
    sleep 1
  done
done
servers=$(jobs -p)
# A page that freezes leaves no trace: CPU time tells a script loop from a stuck browser process.
# Only numbers and the start of the command are kept; the loop ends with this script ($$).
while sleep 5 && kill -0 $$ 2>/dev/null; do
  date -u +%T
  ps -eo pid,etimes,cputimes,stat,wchan:24,args | grep -- "--type=renderer" | grep -v grep | cut -c1-90 || true
done >e2e-logs/renderers.log &
echo "All e2e stacks are ready"
wait $servers
