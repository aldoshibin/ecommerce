



#!/bin/sh
# Wait for MySQL, optionally run migrations and seed data, then start the service.
set -eu

python - <<'PY'
import os
import sys
import time

from sqlalchemy import text
from app.core.database import engine

deadline = time.time() + int(os.getenv("DB_WAIT_SECONDS", "90"))

while True:
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        print("database is reachable", flush=True)
        break
    except Exception as exc:
        if time.time() > deadline:
            sys.exit(f"database not reachable: {exc}")
        print("waiting for the database...", flush=True)
        time.sleep(2)
PY

if [ "${RUN_MIGRATIONS:-0}" = "1" ]; then
    alembic upgrade head
    python -m app.seeds.seed
fi

exec "$@"
