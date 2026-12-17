#!/usr/bin/env bash

set -Eeuo pipefail
umask 077

ROOT="/var/backups/pccom-w8"
SRC="/home/azureuser/W7-TL/source"
DB="pccom-staging-timescaledb-1"

install -d -m 700 "$ROOT"

exec 9>"$ROOT/.backup.lock"
flock -n 9

echo "===== PERIODIC BACKUP START ====="
date -u -Is

echo "===== DISK PREFLIGHT ====="

df -h /

AVAILABLE=$(df -Pk "$ROOT" | awk 'NR==2 {print $4}')

if (( AVAILABLE < 5242880 )); then
    echo "ERROR: Less than 5 GiB of disk space available"
    exit 1
fi

test -d "$SRC/.staging"
test -d /var/lib/pccom/led-media

PROJECT=$(docker inspect "$DB" \
    --format '{{index .Config.Labels "com.docker.compose.project"}}')

test "$PROJECT" = "pccom-staging"

STATE=$(docker inspect "$DB" \
    --format '{{.State.Health.Status}}')

test "$STATE" = "healthy"

STAMP=$(date -u +%Y%m%d-%H%M%S)

OUT="$ROOT/$STAMP"
TMP=$(mktemp -d "$ROOT/.partial-$STAMP-XXXXXX")

trap 'echo "BACKUP FAILED. Partial files: $TMP"' ERR

echo "===== DATABASE BACKUP ====="

date -u -Is > "$TMP/database-backup-start.txt"

docker exec "$DB" sh -ec '
    export PGPASSWORD="$(cat "$POSTGRES_PASSWORD_FILE")"

    exec pg_dump \
        -U "${POSTGRES_USER:-postgres}" \
        -d "${POSTGRES_DB:-pccom_staging}" \
        -Fc
' > "$TMP/pccom_staging.dump"

date -u -Is > "$TMP/database-backup-end.txt"

test -s "$TMP/pccom_staging.dump"

docker exec -i "$DB" pg_restore --list \
    < "$TMP/pccom_staging.dump" \
    > "$TMP/database-restore-list.txt"

echo "DATABASE BACKUP: PASS"

echo "===== DATABASE ROLES ====="

docker exec "$DB" sh -ec '
    export PGPASSWORD="$(cat "$POSTGRES_PASSWORD_FILE")"

    exec pg_dumpall \
        -U "${POSTGRES_USER:-postgres}" \
        --globals-only
' > "$TMP/database-globals.sql"

test -s "$TMP/database-globals.sql"

echo "DATABASE ROLES BACKUP: PASS"

echo "===== SOURCE AND RUNTIME ====="

tar -C /home/azureuser/W7-TL \
    -czf "$TMP/source-runtime.tar.gz" source

tar -tzf "$TMP/source-runtime.tar.gz" >/dev/null

echo "SOURCE RUNTIME BACKUP: PASS"

echo "===== LED MEDIA ====="

tar -C /var/lib/pccom \
    -czf "$TMP/led-media.tar.gz" led-media

tar -tzf "$TMP/led-media.tar.gz" >/dev/null

echo "LED MEDIA BACKUP: PASS"

echo "===== IMAGE INVENTORY ====="

for ID in $(docker ps -aq \
    --filter label=com.docker.compose.project=pccom-staging)
do
    docker inspect "$ID" --format \
        '{{.Name}} {{.Config.Image}} {{.Image}}'
done > "$TMP/image-inventory.txt"

echo "===== BACKUP INTEGRITY ====="

date -u -Is > "$TMP/backup-completed.txt"

(
    cd "$TMP"

    sha256sum ./* > SHA256SUMS
    sha256sum -c SHA256SUMS
)

test ! -e "$OUT"

mv -T "$TMP" "$OUT"

printf '%s\n' "$OUT" > "$ROOT/.latest-success.tmp"

mv -T "$ROOT/.latest-success.tmp" \
      "$ROOT/latest-success"

echo "===== BACKUP SUMMARY ====="

date -u -Is
du -sh "$OUT"

echo "Backup directory: $OUT"

echo "PERIODIC BACKUP: PASS"
