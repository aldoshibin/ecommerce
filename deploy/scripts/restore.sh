#!/usr/bin/env bash
# Restore a backup made by backup.sh. REPLACES the current database and uploads.
#
#   deploy/scripts/restore.sh deploy/backups/20261120-023000            # compose stack
#   MODE=host DB_HOST=127.0.0.1 UPLOADS_DIR=/srv/ecommerce/uploads deploy/scripts/restore.sh <folder>
#
# Asks for confirmation unless CONFIRM=yes. Stop traffic first (docker compose stop web worker) and
# start the API afterwards: it runs any newer migrations on start (alembic upgrade head).
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
[ -f "$HERE/.env" ] && set -a && . "$HERE/.env" && set +a
MODE="${MODE:-compose}"
src="${1:?usage: restore.sh <backup folder>}"
: "${DB_NAME:?}" "${DB_USER:?}" "${DB_PASSWORD:?}"

(cd "$src" && sha256sum -c --quiet SHA256SUMS) || { echo "checksum mismatch in $src: not restoring" >&2; exit 1; }
if [ "${CONFIRM:-}" != yes ]; then
    read -r -p "Replace database '$DB_NAME' and all uploads with $src? Type yes: " answer
    [ "$answer" = yes ] || { echo "aborted"; exit 1; }
fi

if [ "$MODE" = compose ]; then
    C=(docker compose -f "$HERE/docker-compose.yml")
    gunzip -c "$src/db.sql.gz" | "${C[@]}" exec -T -e MYSQL_PWD="$DB_PASSWORD" db mysql -u"$DB_USER" "$DB_NAME"
    "${C[@]}" exec -T api sh -c 'rm -rf /app/uploads/* && tar -C /app -xzf -' < "$src/uploads.tar.gz"
else
    gunzip -c "$src/db.sql.gz" | MYSQL_PWD="$DB_PASSWORD" mysql -h"${DB_HOST:-127.0.0.1}" -P"${DB_PORT:-3306}" -u"$DB_USER" "$DB_NAME"
    : "${UPLOADS_DIR:?}"
    find "$UPLOADS_DIR" -mindepth 1 -delete
    tar -C "$(dirname "$UPLOADS_DIR")" -xzf "$src/uploads.tar.gz"
fi
echo "restore ok from $src"
