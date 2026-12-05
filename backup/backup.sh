#!/bin/sh
# Logical backups of the LabLend database to S3.
#
#   backup.sh loop   (default) first backup 2 min after start, then every
#                    BACKUP_INTERVAL_HOURS (24). Learner Lab servers only run during
#                    sessions, so "after every start" matters more than a fixed hour.
#   backup.sh once   one backup now (used by scripts/aws/11-backup-restore.sh)
#
# Each backup: pg_dump custom format -> pg_restore --list (archive must be readable)
# -> s3://$S3_BUCKET/backups/lablend-<UTC time>.dump. Old backups expire via the
# bucket lifecycle rule (06-s3.sh). Connection settings come from PG* variables.
set -eu
: "${S3_BUCKET:?S3_BUCKET is required}"
INTERVAL_HOURS="${BACKUP_INTERVAL_HOURS:-24}"

run_backup() {
  stamp=$(date -u +%Y%m%d-%H%M%S)
  key="backups/lablend-$stamp.dump"
  tmp="/tmp/lablend-$stamp.dump"
  pg_dump --format=custom --no-owner --file="$tmp"
  pg_restore --list "$tmp" > /dev/null
  aws s3 cp "$tmp" "s3://$S3_BUCKET/$key" --only-show-errors
  size=$(wc -c < "$tmp")
  rm -f "$tmp"
  date -u +%s > /tmp/last_success
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) backup ok: s3://$S3_BUCKET/$key ($size bytes)"
}

case "${1:-loop}" in
  once) run_backup ;;
  loop)
    echo "backup scheduler: first run in 2 minutes, then every ${INTERVAL_HOURS} h"
    sleep 120
    while :; do
      run_backup || echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) backup FAILED" >&2
      sleep $((INTERVAL_HOURS * 3600))
    done ;;
  *) echo "usage: backup.sh [loop|once]" >&2; exit 2 ;;
esac
