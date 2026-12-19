#!/usr/bin/env bash
# Azure bonus - persistence and recovery of the managed data disk; writes
# docs/azure/evidence/disk-snapshot-restore.md.
#
#   Test A  containers removed and recreated (docker compose down / up): data still there
#   Test B  incremental snapshot of lablend-data (filesystem frozen for a consistent copy)
#           -> a NEW managed disk from the snapshot -> attached to the VM at LUN 1
#           -> opened by a throw-away PostgreSQL 16 container: same data as at snapshot time
#   A row written AFTER the snapshot must be missing from the restored copy (proves it is
#   the snapshot's point in time, not the live disk).
#
# The scratch disk is detached and deleted afterwards; the snapshot is kept as a backup.
# Usage: bash scripts/azure/06-snapshot-restore.sh        (~5 minutes)
set -euo pipefail
source "$(dirname "$0")/config.sh"
cd "$(dirname "$0")/../.."
OUT="docs/azure/evidence/disk-snapshot-restore.md"; mkdir -p "$(dirname "$OUT")"
FQDN=$(vm_fqdn); STAMP=$(date +%Y%m%d-%H%M)
SNAP="${DATA_DISK}-snap-$STAMP"; RDISK="${DATA_DISK}-restore-$STAMP"
COMPOSE="~/lablend/scripts/server/dc"
SQL="select (select count(*) from users), (select count(*) from equipment), (select count(*) from bookings), (select count(*) from waitlist), coalesce((select max(id) from bookings), 0)"
pretty() { tr -d '\r' | awk -F'|' 'NF==5 {printf "users=%s equipment=%s bookings=%s waitlist=%s newest_booking=#%s", $1,$2,$3,$4,$5}'; }
dbq() { remote "$COMPOSE exec -T db sh -c 'psql -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -tAc \"$1\"'" | tail -1; }
fingerprint() { dbq "$SQL" | pretty; }
wait_healthy() { for i in $(seq 1 60); do curl -fsS -o "$NULLDEV" --max-time 5 "https://$FQDN/health" 2>/dev/null && return 0; sleep 4; done; return 1; }
verdict() { [[ "$1" == "$2" ]] && echo "**identical**" || echo "**DIFFERENT**"; }

log "Baseline"
BASE=$(fingerprint); ok "$BASE"

log "Test A: containers removed and recreated"
remote "$COMPOSE down && $COMPOSE up -d" >/dev/null; wait_healthy
A_RES=$(fingerprint); ok "$A_RES"

log "Test B: snapshot of $DATA_DISK (CHECKPOINT + fsfreeze for a consistent point in time)"
remote "$COMPOSE exec -T db sh -c 'psql -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -c CHECKPOINT' >/dev/null; sync; sudo fsfreeze -f /data" >/dev/null
B_FP=$(fingerprint 2>/dev/null || true)
DISK_ID=$(azq disk show -g "$RG" -n "$DATA_DISK" --query id -o tsv)
azq snapshot create -g "$RG" -n "$SNAP" --source "$DISK_ID" --incremental true --tags "$TAGS" -o none || { remote "sudo fsfreeze -u /data"; exit 1; }
remote "sudo fsfreeze -u /data" >/dev/null
ok "$SNAP created, /data unfrozen"
[[ -n "$B_FP" ]] || B_FP=$(fingerprint)

log "A change AFTER the snapshot (must not appear in the restored copy)"
BEFORE=$(dbq "select high_value from equipment where id = (select min(id) from equipment)")
dbq "update equipment set high_value = not high_value where id = (select min(id) from equipment)" >/dev/null
AFTER=$(dbq "select high_value from equipment where id = (select min(id) from equipment)")
ok "live: equipment #1 high_value $BEFORE -> $AFTER"

log "Restoring $SNAP to a new disk, attaching it at LUN 1"
SNAP_ID=$(azq snapshot show -g "$RG" -n "$SNAP" --query id -o tsv)
azq disk create -g "$RG" -n "$RDISK" --source "$SNAP_ID" --sku StandardSSD_LRS --tags "$TAGS" -o none
azq vm disk attach -g "$RG" --vm-name "$VM" --name "$RDISK" --lun 1 -o none; ok "$RDISK attached"
B_LOG=$(remote "set -e
  for i in \$(seq 1 30); do for p in /dev/disk/azure/data/by-lun/1 /dev/disk/azure/scsi1/lun1; do [ -e \$p ] && DEV=\$(readlink -f \$p) && break 2; done; sleep 2; done
  echo \"device: \$DEV\"
  sudo mkdir -p /mnt/restore && sudo mount \"\$DEV\" /mnt/restore
  echo 'mounted the restored copy at /mnt/restore:'; sudo ls /mnt/restore
  docker run -d --name lablend-restore-check -v /mnt/restore/postgres:/var/lib/postgresql/data postgres:16-alpine >/dev/null
  for i in \$(seq 1 30); do docker exec lablend-restore-check pg_isready -q 2>/dev/null && break; sleep 2; done
  U=\$(grep '^POSTGRES_USER=' ~/lablend/.env | cut -d= -f2); D=\$(grep '^POSTGRES_DB=' ~/lablend/.env | cut -d= -f2)
  echo -n 'restored database: '; docker exec lablend-restore-check psql -U \"\$U\" -d \"\$D\" -tAc \"$SQL\"
  echo -n 'restored equipment #1 high_value: '; docker exec lablend-restore-check psql -U \"\$U\" -d \"\$D\" -tAc 'select high_value from equipment where id = (select min(id) from equipment)'
  docker rm -f lablend-restore-check >/dev/null
  sudo umount /mnt/restore && echo 'unmounted'")
echo "$B_LOG" | sed 's/^/    /'
B_RES=$(echo "$B_LOG" | sed -n 's/^restored database: //p' | pretty)
R_VAL=$(echo "$B_LOG" | sed -n 's/^restored equipment #1 high_value: //p' | tr -d '\r')

log "Undo the test change and remove the scratch disk"
dbq "update equipment set high_value = not high_value where id = (select min(id) from equipment)" >/dev/null
azq vm disk detach -g "$RG" --vm-name "$VM" --name "$RDISK" -o none
azq disk delete -g "$RG" -n "$RDISK" --yes -o none; ok "$RDISK deleted (snapshot $SNAP kept as a backup)"
SNAP_INFO=$(azq snapshot show -g "$RG" -n "$SNAP" --query '{name:name, source:creationData.sourceResourceId, sizeGiB:diskSizeGB, incremental:incremental, created:timeCreated, state:provisioningState}' -o yaml \
            | sed -E 's#/subscriptions/[^/]+/resourceGroups/#.../resourceGroups/#')

{
  echo "# Azure managed disk: persistence, snapshot and restore"
  echo
  echo "**Type of evidence:** measured. Generated by \`scripts/azure/06-snapshot-restore.sh\` on $(date '+%Y-%m-%d %H:%M')."
  echo
  echo "PostgreSQL data is bind-mounted from \`/data\`, an ext4 filesystem on the separate managed disk \`$DATA_DISK\` (LUN 0). Containers and the OS disk hold no state. Each test compares the same database fingerprint: row counts and the newest booking id."
  echo
  echo "| Test | What happened | Database afterwards | Compared with before |"
  echo "|---|---|---|---|"
  echo "| Baseline | live database | \`$BASE\` | |"
  echo "| A. Containers recreated | \`docker compose down\` then \`up -d\` | \`$A_RES\` | $(verdict "$BASE" "$A_RES") |"
  echo "| B. Snapshot restored | snapshot \`$SNAP\` → new disk → LUN 1 → scratch PostgreSQL 16 | \`$B_RES\` | $(verdict "$B_FP" "$B_RES") (with the live database at snapshot time) |"
  echo
  echo "**Point in time.** After the snapshot, equipment #1's \`high_value\` flag was flipped on the live disk (\`$BEFORE\` → \`$AFTER\`). The restored copy shows \`$R_VAL\`: $( [[ "$R_VAL" == "$BEFORE" ]] && echo "the change made after the snapshot is **not** in it, so the restore returns the snapshot's point in time" || echo "**unexpected: the restored value differs from the value at snapshot time**" ). The test change was undone afterwards."
  echo
  echo "Before the snapshot the database ran a \`CHECKPOINT\` and \`/data\` was frozen with \`fsfreeze\` while the snapshot was taken, so the copy is consistent. The snapshot is incremental (only changed blocks are stored and billed). The scratch disk was detached and deleted; the snapshot is kept as a backup."
  echo
  echo "## Restore log (on the VM)"
  printf '\n```\n%s\n```\n' "$B_LOG"
  echo
  echo "## Snapshot"
  printf '\n```yaml\n%s\n```\n' "$SNAP_INFO"
} > "$OUT"
ok "wrote $OUT"
