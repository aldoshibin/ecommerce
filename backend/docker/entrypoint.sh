#!/bin/sh
# Container entrypoint for the API and worker images.
#   1. wait for MySQL (up to DB_WAIT_SECONDS, default 90)
#   2. when RUN_MIGRATIONS=1 (the "api" service only): alembic upgrade head + the idempotent seed
#   3. exec the command (uvicorn / the worker) so it receives SIGTERM directly
set -eu

python - <<'PY'
import os, sys, time
from sqlalchemy import create_engine, text
from app.core.config import settings
deadline = time.time() + int(os.getenv("DB_WAIT_SECONDS", "90"))
engine = create_engine(settings.DATABASE_URL, pool_pre_ping=True)
while True:
    try:
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        print("database is reachable", flush=True)
        break
    except Exception as exc:  # noqa: BLE001
        if time.time() > deadline:
            sys.exit(f"database not reachable: {exc}")
        print("waiting for the database...", flush=True)
        time.sleep(2)
PY

if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
    alembic upgrade head
    python -m app.seeds.seed        # roles, permissions, settings, pages, super admin: safe to run on every start
fi

exec "$@"
