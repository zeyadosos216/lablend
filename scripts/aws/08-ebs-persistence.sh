#!/usr/bin/env bash
# Phase 6 evidence (R4 storage persistence): proves that LabLend's data lives on
# the separate EBS data volume (/data), not inside containers or the instance,
# and writes docs/evidence/aws-ebs-persistence.md.
#
#   Test A  containers removed and recreated (docker compose down / up)
#   Test B  EC2 instance stopped and started (new public IP, same EBS volume)
#   Test C  EBS snapshot of the data volume, restored to a NEW volume and opened
#           by a throw-away PostgreSQL container: the backup really restores
#
# After each test the same fingerprint is read from the database:
#   number of users, equipment, bookings, waitlist rows and the newest booking.
# Takes ~6-10 minutes (stop/start + snapshot). Run 04-deploy.sh afterwards is NOT
# needed: this script refreshes PUBLIC_BASE_URL for the new IP itself.
#
# Usage: bash scripts/aws/08-ebs-persistence.sh
set -euo pipefail
source "$(dirname "$0")/config.sh"
cd "$(dirname "$0")/../.."
OUT="docs/evidence/aws-ebs-persistence.md"
KEY="${SSH_KEY:-$HOME/.ssh/labsuser.pem}"
NULLDEV=/dev/null; [[ "${OSTYPE:-}" == msys* || "${OSTYPE:-}" == cygwin* ]] && NULLDEV=NUL
pause() { python -c "import time,sys; time.sleep(float(sys.argv[1]))" "$1"; }

INSTANCE_ID=$(awsq ec2 describe-instances --filters "$(tag_filter ${PROJECT}-host)" "Name=instance-state-name,Values=running" \
               --query 'Reservations[0].Instances[0].InstanceId' --output text)
[[ "$INSTANCE_ID" != "None" ]] || { echo "No running ${PROJECT}-host"; exit 1; }
DATA_VOL=$(awsq ec2 describe-volumes --filters "$(tag_filter ${PROJECT}-data)" --query 'Volumes[0].VolumeId' --output text)
AZ_VOL=$(awsq ec2 describe-volumes --volume-ids "$DATA_VOL" --query 'Volumes[0].AvailabilityZone' --output text)
ip_of() { awsq ec2 describe-instances --instance-ids "$INSTANCE_ID" --query 'Reservations[0].Instances[0].PublicIpAddress' --output text; }
IP=$(ip_of)
remote() { ssh -i "$KEY" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=10 "ec2-user@$IP" "$@" 2>&1 | { grep -vE 'post-quantum|store now|openssh.com/pq' || true; }; }
COMPOSE="~/lablend/scripts/server/dc"
# No quotes inside the SQL (it travels through ssh and sh -c); psql -A joins the columns with "|".
SQL="select (select count(*) from users), (select count(*) from equipment), (select count(*) from bookings), (select count(*) from waitlist), coalesce((select max(id) from bookings), 0)"
pretty() { tr -d '\r' | awk -F'|' 'NF==5 {printf "users=%s equipment=%s bookings=%s waitlist=%s newest_booking=#%s", $1,$2,$3,$4,$5}'; }
fingerprint() { remote "$COMPOSE exec -T db sh -c 'psql -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -tAc \"$SQL\"'" | tail -1 | pretty; }
wait_healthy() {
  for i in $(seq 1 60); do
    curl -fsS -o "$NULLDEV" --max-time 5 "http://$IP/health" 2>/dev/null && return 0; pause 5
  done; echo "app did not become healthy on $IP"; return 1
}
wait_ssh() { for i in $(seq 1 40); do remote true >/dev/null 2>&1 && return 0; pause 5; done; return 1; }
md() { printf '\n```\n%s\n```\n' "$1"; }

log "Baseline"
BASE=$(fingerprint); ok "$BASE"
MOUNT=$(remote "findmnt -no SOURCE,SIZE,FSTYPE,TARGET /data; df -h /data | tail -1; sudo du -sh /data/postgres /data/uploads")

# ---- Test A: containers recreated ----------------------------------------------------
log "Test A: docker compose down, then up"
A_LOG=$(remote "$COMPOSE down 2>&1 | tail -4; docker ps -a --format '{{.Names}}' | grep -c lablend || true; $COMPOSE up -d 2>&1 | tail -3")
wait_healthy
A_RES=$(fingerprint); ok "$A_RES"

# ---- Test B: EC2 stop / start --------------------------------------------------------
log "Test B: stopping the instance"
OLD_IP=$IP
awsq ec2 stop-instances --instance-ids "$INSTANCE_ID" >/dev/null
awsq ec2 wait instance-stopped --instance-ids "$INSTANCE_ID"; ok "stopped"
awsq ec2 start-instances --instance-ids "$INSTANCE_ID" >/dev/null
awsq ec2 wait instance-running --instance-ids "$INSTANCE_ID"
IP=$(ip_of); ok "running again, public IP $OLD_IP -> $IP"
wait_ssh
remote "cd ~/lablend && sed -i 's#^PUBLIC_BASE_URL=http://.*#PUBLIC_BASE_URL=http://$IP#' .env" >/dev/null
B_UP=$(remote "uptime -p; findmnt -no SOURCE,TARGET /data; docker ps --format '{{.Names}}  {{.Status}}'")
remote "$COMPOSE up -d 2>&1 | tail -2" >/dev/null   # picks up the new PUBLIC_BASE_URL
wait_healthy
B_RES=$(fingerprint); ok "$B_RES"

# ---- Test C: snapshot + restore ------------------------------------------------------
log "Test C: snapshot of $DATA_VOL (filesystem frozen for a consistent point in time)"
remote "$COMPOSE exec -T db sh -c 'psql -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -c CHECKPOINT' >/dev/null; sync; sudo fsfreeze -f /data" >/dev/null
SNAP=$(awsq ec2 create-snapshot --volume-id "$DATA_VOL" --description "LabLend data volume (persistence test)" \
        --tag-specifications "ResourceType=snapshot,Tags=[{Key=Name,Value=${PROJECT}-data-test},{Key=Project,Value=$PROJECT}]" \
        --query SnapshotId --output text) || true
remote "sudo fsfreeze -u /data" >/dev/null
[[ "$SNAP" == snap-* ]] || { echo "create-snapshot failed"; exit 1; }
ok "$SNAP started, /data unfrozen"
C_FP=$(fingerprint)   # what the snapshot must contain
awsq ec2 wait snapshot-completed --snapshot-ids "$SNAP"; ok "snapshot completed"

log "Restoring $SNAP to a new volume and opening it with a scratch PostgreSQL"
RVOL=$(awsq ec2 create-volume --snapshot-id "$SNAP" --availability-zone "$AZ_VOL" --volume-type gp3 \
        --tag-specifications "$(tags volume ${PROJECT}-restore-test)" --query VolumeId --output text)
awsq ec2 wait volume-available --volume-ids "$RVOL"
awsq ec2 attach-volume --volume-id "$RVOL" --instance-id "$INSTANCE_ID" --device /dev/sdg >/dev/null
awsq ec2 wait volume-in-use --volume-ids "$RVOL"; ok "restored volume $RVOL attached"
RSERIAL=${RVOL/-/}
C_LOG=$(remote "set -e
  for i in \$(seq 1 30); do DEV=\$(readlink -f /dev/disk/by-id/nvme-Amazon_Elastic_Block_Store_$RSERIAL 2>/dev/null || true); [ -b \"\$DEV\" ] && break; sleep 2; done
  echo \"device: \$DEV\"
  sudo mkdir -p /mnt/restore && sudo mount -o nouuid \"\$DEV\" /mnt/restore
  echo 'mounted the restored copy at /mnt/restore:'; sudo ls /mnt/restore
  docker run -d --name lablend-restore-check -v /mnt/restore/postgres:/var/lib/postgresql/data postgres:16-alpine >/dev/null
  for i in \$(seq 1 30); do docker exec lablend-restore-check pg_isready -q 2>/dev/null && break; sleep 2; done
  U=\$(grep '^POSTGRES_USER=' ~/lablend/.env | cut -d= -f2); D=\$(grep '^POSTGRES_DB=' ~/lablend/.env | cut -d= -f2)
  echo -n 'restored database: '; docker exec lablend-restore-check psql -U \"\$U\" -d \"\$D\" -tAc \"$SQL\"
  docker rm -f lablend-restore-check >/dev/null
  sudo umount /mnt/restore && echo 'unmounted'")
echo "$C_LOG" | sed 's/^/    /'
C_RES=$(echo "$C_LOG" | sed -n 's/^restored database: //p' | pretty)
awsq ec2 detach-volume --volume-id "$RVOL" >/dev/null
awsq ec2 wait volume-available --volume-ids "$RVOL"
awsq ec2 delete-volume --volume-id "$RVOL"; ok "scratch volume $RVOL deleted (snapshot $SNAP kept as a backup)"
SNAP_INFO=$(awsq ec2 describe-snapshots --snapshot-ids "$SNAP" --query 'Snapshots[0].{Id:SnapshotId,Volume:VolumeId,SizeGiB:VolumeSize,State:State,Started:StartTime,Encrypted:Encrypted}' --output table)

verdict() { [[ "$1" == "$2" ]] && echo "**identical**" || echo "**DIFFERENT**"; }
{
  echo "# EBS persistence tests (R4)"
  echo
  echo "**Type of evidence:** measured. Generated by \`scripts/aws/08-ebs-persistence.sh\` on $(date '+%Y-%m-%d %H:%M')."
  echo
  echo "PostgreSQL data and local uploads are bind-mounted from \`/data\`, an XFS filesystem on the separate EBS volume \`$DATA_VOL\` (\`${PROJECT}-data\`, DeleteOnTermination = false). Containers and the root disk hold no state. Each test compares the same database fingerprint: row counts and the newest booking id."
  echo
  echo "| Test | What happened | Fingerprint after | Compared with before |"
  echo "|---|---|---|---|"
  echo "| Baseline | — | \`$BASE\` | — |"
  echo "| A. Containers recreated | \`docker compose down\` removed both containers and the network; \`up -d\` created new ones | \`$A_RES\` | $(verdict "$BASE" "$A_RES") |"
  echo "| B. EC2 stop / start | instance stopped and started; public IP changed $OLD_IP → $IP; containers came back by themselves (\`restart: unless-stopped\`) | \`$B_RES\` | $(verdict "$BASE" "$B_RES") |"
  echo "| C. Snapshot restored | snapshot \`$SNAP\` → new volume → mounted → opened by a scratch PostgreSQL 16 container | \`$C_RES\` | $(verdict "$C_FP" "$C_RES") (with the live database at snapshot time) |"
  echo
  echo "## Where the data lives"; md "$MOUNT"
  echo
  echo "## Test A log (\`down\`, containers left, \`up\`)"; md "$A_LOG"
  echo
  echo "## Test B: host after the restart"; md "$B_UP"
  echo
  echo "## Test C: snapshot and restore"
  echo
  echo "Before the snapshot the database ran a \`CHECKPOINT\` and \`/data\` was frozen with \`fsfreeze\` for the moment the snapshot was taken, so the copy is consistent. The restore ran on a new gp3 volume created from the snapshot (mounted with \`nouuid\` because it is a block-for-block copy of the live filesystem); the scratch volume was deleted afterwards and the snapshot kept as a backup."
  md "$SNAP_INFO"
  md "$C_LOG"
} > "$OUT"
ok "wrote $OUT"
echo
echo "    App: http://$IP"
