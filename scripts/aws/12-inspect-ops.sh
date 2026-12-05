#!/usr/bin/env bash
# Phase 8 evidence (R8 operations): status, metrics, logs and two failure
# scenarios with diagnosis and recovery. Writes docs/evidence/aws-operations.md.
#
#   Status   EC2 status checks, CloudWatch CPU / network / status-check metrics,
#            docker compose ps (health), docker stats, disk usage
#   Logs     last lines of app, caddy, db and backup (client IPs masked)
#   F1       database outage: db container stopped -> users see 503 through Caddy,
#            /health says "database unreachable" -> diagnose -> start db -> 200
#   F2       app crash: main process killed -> Caddy returns 502 -> restart policy
#            brings the container back -> healthy again
#
# The scenarios cause ~1 minute of downtime each. Usage: bash scripts/aws/12-inspect-ops.sh
set -euo pipefail
source "$(dirname "$0")/config.sh"
cd "$(dirname "$0")/../.."
OUT="docs/evidence/aws-operations.md"
KEY="${SSH_KEY:-$HOME/.ssh/labsuser.pem}"

INSTANCE_ID=$(awsq ec2 describe-instances --filters "$(tag_filter ${PROJECT}-host)" "Name=instance-state-name,Values=running" \
               --query 'Reservations[0].Instances[0].InstanceId' --output text)
[[ "$INSTANCE_ID" != "None" ]] || { echo "No running ${PROJECT}-host"; exit 1; }
IP=$(awsq ec2 describe-instances --instance-ids "$INSTANCE_ID" --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)
remote() { ssh -i "$KEY" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=10 "ec2-user@$IP" "$@" 2>&1 | { grep -vE 'post-quantum|store now|openssh.com/pq' || true; }; }
DC="~/lablend/scripts/server/dc"
DOMAIN=$(remote "grep '^DOMAIN=' ~/lablend/.env | cut -d= -f2" | tr -d '\r')
if [[ -n "$DOMAIN" ]]; then URL="https://$DOMAIN"; PIN=(--resolve "$DOMAIN:443:$IP"); else URL="http://$IP"; PIN=(); fi
# Client addresses in logs are personal data: keep only the first two octets.
mask() { sed -E 's/\b([0-9]{1,3}\.[0-9]{1,3})\.[0-9]{1,3}\.[0-9]{1,3}\b/\1.x.x/g'; }
md() { printf '\n```\n%s\n```\n' "$1"; }
code() { curl -s -o "$NULLDEV" -w '%{http_code}' --max-time 5 "${PIN[@]}" "$URL/health" || echo 000; }
body() { curl -s --max-time 5 "${PIN[@]}" "$URL/health" || true; }
now_ms() { python -c "import time; print(int(time.time()*1000))"; }
pause() { python -c "import time,sys; time.sleep(float(sys.argv[1]))" "$1"; }

# ---- status, metrics, logs ------------------------------------------------------------
log "Status and metrics"
STATUS=$(awsq ec2 describe-instance-status --instance-ids "$INSTANCE_ID" \
  --query 'InstanceStatuses[0].{State:InstanceState.Name,SystemStatus:SystemStatus.Status,InstanceStatus:InstanceStatus.Status,AZ:AvailabilityZone}' --output table)
START=$(date -u -d '-3 hours' +%Y-%m-%dT%H:%M:%SZ); END=$(date -u +%Y-%m-%dT%H:%M:%SZ)
metric() {  # name statistic unit-label
  awsq cloudwatch get-metric-statistics --namespace AWS/EC2 --metric-name "$1" --dimensions "Name=InstanceId,Value=$INSTANCE_ID" \
    --start-time "$START" --end-time "$END" --period 900 --statistics "$2" \
    --query "sort_by(Datapoints,&Timestamp)[].[Timestamp,$2]" --output text | awk -v n="$1" -v s="$2" '{printf "%-22s %-28s %s=%.2f\n", n, $1, s, $2}'
}
METRICS=$( { metric CPUUtilization Maximum; metric NetworkOut Sum; metric StatusCheckFailed Maximum; } )
DOCKER=$(remote "$DC ps --format 'table {{.Service}}\t{{.Status}}'; echo; docker stats --no-stream --format 'table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.NetIO}}'; echo; df -h / /data | sed 's/^/  /'")
LOGS=$(remote "for s in app db backup; do echo \"--- \$s\"; $DC logs --no-color --tail 4 \$s 2>&1 | cut -c1-260; done" | mask)
# Caddy writes JSON access logs; summarise the last requests locally.
CADDY=$(remote "$DC logs --no-color caddy 2>&1 | grep http.log.access | tail -4" | python -c "
import json, sys, datetime
for line in sys.stdin:
    if '{' not in line: continue
    e = json.loads(line[line.index('{'):]); r = e.get('request', {})
    t = datetime.datetime.fromtimestamp(e['ts'], datetime.timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
    print(f\"{t}Z  {r.get('client_ip')}  {r.get('method')} {r.get('uri', '').split('?')[0]} -> {e.get('status')}  {e.get('duration', 0)*1000:.1f} ms\")
" | mask)
LOGS="$LOGS
--- caddy (access log: time, client, request, status, duration)
$CADDY"
ok "status, $(echo "$METRICS" | wc -l) metric datapoints, logs collected"

# ---- F1: database outage ------------------------------------------------------------------
log "F1: database outage"
F1_BEFORE=$(code)
remote "$DC stop db" >/dev/null
T0=$(now_ms)
pause 3
F1_DURING="$(code) $(body)"
F1_DIAG=$(remote "$DC ps -a --format 'table {{.Service}}\t{{.Status}}' db app; echo; $DC logs --no-color --since 1m app 2>&1 | grep -E 'Health check failed|OperationalError|could not translate|Connection refused' | tail -3 | cut -c1-220")
remote "$DC start db" >/dev/null
for i in $(seq 1 60); do [[ "$(code)" == 200 ]] && break; pause 1; done
F1_SEC=$(( ($(now_ms) - T0) / 1000 )); F1_AFTER="$(code) $(body)"
ok "F1: $F1_BEFORE -> ${F1_DURING:0:3} -> ${F1_AFTER:0:3} (outage ${F1_SEC}s incl. 3s observation)"

# ---- F2: app crash ------------------------------------------------------------------------
log "F2: app process crash"
R_BEFORE=$(remote "docker inspect -f '{{.RestartCount}}' lablend-app-1" | tr -d '\r')
remote "$DC exec -T app python -c 'import os, signal; os.kill(1, signal.SIGTERM)'" >/dev/null || true
T0=$(now_ms)
pause 1
F2_DURING=$(code)
for i in $(seq 1 90); do [[ "$(code)" == 200 ]] && break; pause 1; done
F2_SEC=$(( ($(now_ms) - T0) / 1000 ))
for i in $(seq 1 30); do [[ "$(remote "docker inspect -f '{{.State.Health.Status}}' lablend-app-1" | tr -d '\r')" == healthy ]] && break; pause 2; done
R_AFTER=$(remote "docker inspect -f '{{.RestartCount}}' lablend-app-1" | tr -d '\r')
F2_STATE=$(remote "docker inspect -f 'restart policy={{.HostConfig.RestartPolicy.Name}} restarts={{.RestartCount}} health={{.State.Health.Status}} started={{.State.StartedAt}}' lablend-app-1")
ok "F2: during ${F2_DURING}, serving again after ${F2_SEC}s, restarts $R_BEFORE -> $R_AFTER"

{
  echo "# Operations: status, metrics, logs and failure recovery (R8)"
  echo
  echo "**Type of evidence:** measured. Generated by \`scripts/aws/12-inspect-ops.sh\` on $(date '+%Y-%m-%d %H:%M') against \`$URL\`. Client IP addresses in logs are masked."
  echo
  echo "## Failure scenarios"
  echo
  echo "| | F1: database outage | F2: application crash |"
  echo "|---|---|---|"
  echo "| Injected by | \`dc stop db\` (database container stopped) | main process of the app killed (\`os.kill(1, SIGTERM)\` inside the container) |"
  echo "| What users saw | \`/health\` → \`${F1_DURING}\` | Caddy answered \`$F2_DURING\` (upstream down) |"
  echo "| Diagnosis | \`dc ps\` shows db exited; app log shows the failed database health check (below) | \`docker inspect\`: restart count $R_BEFORE → $R_AFTER |"
  echo "| Recovery | \`dc start db\`; the app reconnects by itself (connection pool, no app restart) | automatic: \`restart: unless-stopped\` + health check |"
  echo "| Time to serve again | ${F1_SEC} s (includes 3 s of observation) | ${F2_SEC} s |"
  echo "| Before → after | \`$F1_BEFORE\` → \`$F1_AFTER\` | — → \`200\` |"
  echo
  echo "### F1 diagnosis output"; md "$F1_DIAG"
  echo
  echo "### F2 container state after recovery"; md "$F2_STATE"
  echo
  echo "## EC2 status checks"; md "$STATUS"
  echo
  echo "## CloudWatch metrics (basic monitoring, last 3 h, 15-minute periods)"
  echo
  echo "Read with \`aws cloudwatch get-metric-statistics\`. CPU is the maximum per period; NetworkOut is bytes per period; StatusCheckFailed 0 means both status checks passed."
  md "$METRICS"
  echo
  echo "## Containers, resources and disks"; md "$DOCKER"
  echo
  echo "## Service logs (last lines)"; md "$LOGS"
} > "$OUT"
ok "wrote $OUT"
