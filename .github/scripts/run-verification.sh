#!/usr/bin/env bash
set -euo pipefail
name="citylens_verify_${GITHUB_RUN_ID:-local}"
password="$(python -c 'import secrets;print(secrets.token_hex(20))')"
cleanup() { docker rm -f "$name" >/dev/null 2>&1 || true; }
trap cleanup EXIT
docker run -d --name "$name" -p 127.0.0.1:54330:5432 \
  --tmpfs /var/lib/postgresql/data:rw \
  -e POSTGRES_DB=citylens_test -e POSTGRES_USER=verify \
  -e "POSTGRES_PASSWORD=$password" postgis/postgis:17-3.5 >/dev/null
for attempt in $(seq 1 60); do
  if docker exec "$name" pg_isready -U verify -d citylens_test >/dev/null 2>&1; then
    break
  fi
  if [ "$attempt" -eq 60 ]; then
    echo 'PostGIS test database did not become ready' >&2
    exit 1
  fi
  sleep 1
done
export TEST_DATABASE_URL="postgresql://verify:$password@127.0.0.1:54330/citylens_test"
export PYTHON_DOTENV_DISABLED=1
# The real-data browser check imports the FastAPI app while pytest runs from
# backend/verification for its independent reference-module imports.
export PYTHONPATH="$(pwd)${PYTHONPATH:+:$PYTHONPATH}"
cd backend/verification
python -m pytest --run-realdata -q
