#!/usr/bin/env bash
set -euo pipefail

container=""
api_pid=""
cleanup() {
  if [[ -n "$api_pid" ]]; then
    kill "$api_pid" 2>/dev/null || true
  fi
  if [[ -n "$container" ]]; then
    docker stop "$container" >/dev/null
  fi
}
trap cleanup EXIT
trap 'exit 0' INT TERM

if [[ -z "${TORI_E2E_DATABASE_URL:-}" ]]; then
  container=$(docker run --rm --detach --publish 127.0.0.1::5432 \
    --env POSTGRES_HOST_AUTH_METHOD=trust --env POSTGRES_DB=tori \
    pgvector/pgvector:1.0.0-pg18-trixie@sha256:63e9cea029fb69c2afb405eadc3e39e40d0619028d7745d203c04fd3352d3f2d)
  for attempt in {1..30}; do
    if docker exec "$container" pg_isready -q -h 127.0.0.1 -U postgres -d tori; then
      break
    fi
    if [[ "$attempt" == 30 ]]; then
      docker logs "$container" >&2
      exit 1
    fi
    sleep 1
  done
  address=$(docker port "$container" 5432/tcp)
  TORI_E2E_DATABASE_URL="postgresql+psycopg://postgres@$address/tori"
fi

cd "$(dirname "$0")/../../backend"
mkdir -p ../frontend/e2e-logs
export DATABASE_URL="$TORI_E2E_DATABASE_URL"
export TORI_CASH_ENABLED=1
export TORI_REFRESH_RATES=0
# Placement needs a configured key; local-api.py replaces every Stripe call.
export STRIPE_SECRET_KEY=sk_test_browser_fixture
uv run --locked alembic upgrade head
uv run --locked python -m tori.demo
uv run --locked python - <<'PY'
from pathlib import Path

from tori.db import database_engine

with database_engine().begin() as connection:
    connection.exec_driver_sql(Path("../frontend/e2e/checkout-fixture.sql").read_text())
    connection.exec_driver_sql(Path("../frontend/e2e/journal-fixture.sql").read_text())
PY
# CI keeps this log after a failure: no query strings and no database parameters, they can hold tokens.
# sed ignores the signal that stops the stack and ends with the API, so the last lines are kept.
uv run --locked python -m uvicorn local-api:app --app-dir ../frontend/e2e --host 127.0.0.1 --port "${TORI_E2E_API_PORT:-18080}" \
  > >(trap '' INT TERM; exec sed -u -e 's/?[^ "]*/?…/' -e '/^\[parameters: /d' >"../frontend/e2e-logs/api-${TORI_E2E_API_PORT:-18080}.log") 2>&1 &
api_pid=$!
wait "$api_pid"
