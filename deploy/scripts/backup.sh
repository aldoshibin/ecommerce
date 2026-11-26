#!/usr/bin/env bash
# Back up the database and uploaded images into one timestamped folder; prune old backups.
#
#   deploy/scripts/backup.sh                       # compose stack (run from anywhere)
#   MODE=host DB_HOST=127.0.0.1 UPLOADS_DIR=/srv/ecommerce/uploads deploy/scripts/backup.sh   # no Docker
#
# Env: BACKUP_DIR (default deploy/backups), KEEP_DAYS (default 14), and DB_NAME / DB_USER / DB_PASSWORD
#      (read from deploy/.env when present). Cron example (02:30 daily):
#   30 2 * * *  /srv/ecommerce/deploy/scripts/backup.sh >> /var/log/ecommerce-backup.log 2>&1
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
[ -f "$HERE/.env" ] && set -a && . "$HERE/.env" && set +a
MODE="${MODE:-compose}"
BACKUP_DIR="${BACKUP_DIR:-$HERE/backups}"
KEEP_DAYS="${KEEP_DAYS:-14}"
: "${DB_NAME:?}" "${DB_USER:?}" "${DB_PASSWORD:?}"

stamp="$(date +%Y%m%d-%H%M%S)"
out="$BACKUP_DIR/$stamp"
mkdir -p "$out"
umask 077                                   # dumps hold customer data: owner-only

dump_args=(--single-transaction --quick --routines --triggers --no-tablespaces --set-gtid-purged=OFF
           --default-character-set=utf8mb4 -u"$DB_USER" "$DB_NAME")
if [ "$MODE" = compose ]; then
    docker compose -f "$HERE/docker-compose.yml" exec -T -e MYSQL_PWD="$DB_PASSWORD" db mysqldump "${dump_args[@]}" | gzip > "$out/db.sql.gz"
    docker compose -f "$HERE/docker-compose.yml" exec -T api tar -C /app -czf - uploads > "$out/uploads.tar.gz"
else
    MYSQL_PWD="$DB_PASSWORD" mysqldump -h"${DB_HOST:-127.0.0.1}" -P"${DB_PORT:-3306}" "${dump_args[@]}" | gzip > "$out/db.sql.gz"
    tar -C "$(dirname "${UPLOADS_DIR:?}")" -czf "$out/uploads.tar.gz" "$(basename "$UPLOADS_DIR")"
fi

# A dump that didn't finish has no completion line: refuse to call it a backup.
gunzip -c "$out/db.sql.gz" | tail -n 1 | grep -q "Dump completed" || { echo "backup FAILED: incomplete dump in $out" >&2; exit 1; }
tar -tzf "$out/uploads.tar.gz" > /dev/null
(cd "$out" && sha256sum db.sql.gz uploads.tar.gz > SHA256SUMS)
echo "backup ok: $out ($(du -sh "$out" | cut -f1))"

find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d -mtime +"$KEEP_DAYS" -print -exec rm -rf {} +
