#!/usr/bin/env bash
# Phase 5 (R1, R6): deploy the committed version of LabLend to the EC2 host and
# start it with Docker Compose. Safe to re-run for every new version.
#
#  1. waits until the first-boot bootstrap (Docker, /data mount) has finished
#  2. copies the repository at HEAD (git archive) to ~/lablend on the server
#  3. creates ~/lablend/.env ON THE SERVER with fresh random secrets (first deploy
#     only; secrets never leave the server and are never committed)
#  4. docker compose up -d --build via scripts/server/dc (data on the EBS volume;
#     + Caddy/HTTPS once DOMAIN is set by 09-https.sh)
#  5. checks /health from this computer, over the internet (https:// when a domain is set)
#
# Usage: bash scripts/aws/04-deploy.sh      (SSH key: ~/.ssh/labsuser.pem)
set -euo pipefail
source "$(dirname "$0")/config.sh"
cd "$(dirname "$0")/../.."

KEY="${SSH_KEY:-$HOME/.ssh/labsuser.pem}"
[[ -f "$KEY" ]] || { echo "SSH key not found: $KEY"; exit 1; }
IP=$(awsq ec2 describe-instances --filters "$(tag_filter ${PROJECT}-host)" "Name=instance-state-name,Values=running" \
      --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)
[[ "$IP" != "None" ]] || { echo "No running ${PROJECT}-host - run 03-ec2.sh first"; exit 1; }
SSH=(ssh -i "$KEY" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=10 -o ServerAliveInterval=30 "ec2-user@$IP")

if [[ -n "$(git status --porcelain)" ]]; then
  echo "Note: uncommitted changes are NOT deployed (deploying $(git rev-parse --short HEAD))."
fi

log "Waiting for SSH on $IP"
for i in $(seq 1 30); do "${SSH[@]}" true 2>/dev/null && break; sleep 5; done
ok "connected"

log "Waiting for first-boot bootstrap (Docker + /data)"
"${SSH[@]}" 'for i in $(seq 1 120); do
  grep -q LABLEND_BOOTSTRAP_DONE /var/log/lablend-bootstrap.log 2>/dev/null && exit 0; sleep 5; done
  echo "bootstrap did not finish:"; sudo tail -20 /var/log/lablend-bootstrap.log; exit 1'
"${SSH[@]}" 'docker --version; docker compose version; findmnt -no SOURCE,SIZE,FSTYPE /data' | sed 's/^/    /'

log "Copying LabLend $(git rev-parse --short HEAD) to the server"
git archive --format=tar HEAD | "${SSH[@]}" 'mkdir -p ~/lablend && tar -x -C ~/lablend'
ok "code in ~/lablend"

log "Server configuration (.env)"
"${SSH[@]}" "IP=$IP bash -s" <<'REMOTE'
set -euo pipefail
cd ~/lablend
if [[ ! -f .env ]]; then
  umask 077
  cat > .env <<EOF
# Generated on the server by 04-deploy.sh. Never commit this file.
POSTGRES_DB=lablend
POSTGRES_USER=lablend
POSTGRES_PASSWORD=$(openssl rand -hex 24)
SECRET_KEY=$(openssl rand -hex 32)
APP_TIMEZONE=Africa/Cairo
PUBLIC_BASE_URL=http://$IP
APP_BIND=0.0.0.0
APP_PORT=80
STORAGE_BACKEND=local
S3_BUCKET=
AWS_REGION=us-east-1
PRESIGN_SECONDS=300
DOMAIN=
SEED_DEMO_DATA=true
DEMO_PASSWORD=Lab-$(openssl rand -hex 8)
EOF
  echo "    ✓ created .env with random secrets (mode 600)"
else
  echo "    ✓ .env exists (secrets kept)"
fi
# Until HTTPS + DNS are set up, links use the current public IP (it changes on restart).
grep -q '^PUBLIC_BASE_URL=https://' .env || sed -i "s#^PUBLIC_BASE_URL=.*#PUBLIC_BASE_URL=http://$IP#" .env
grep -q '^DOMAIN=' .env || echo 'DOMAIN=' >> .env
chmod +x scripts/server/dc
REMOTE
DOMAIN=$("${SSH[@]}" "grep '^DOMAIN=' ~/lablend/.env | cut -d= -f2" 2>/dev/null | tr -d '\r')
URL="http://$IP"; [[ -n "$DOMAIN" ]] && URL="https://$DOMAIN"

log "Starting containers (build on the server)"
"${SSH[@]}" '~/lablend/scripts/server/dc up -d --build --remove-orphans 2>&1 | tail -5'
if [[ -n "$DOMAIN" ]]; then   # apply a changed Caddyfile without dropping connections
  "${SSH[@]}" '~/lablend/scripts/server/dc exec -T caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile 2>&1 | tail -1' | sed 's/^/    caddy: /' || true
fi
"${SSH[@]}" 'for i in $(seq 1 40); do
  s=$(docker inspect -f "{{.State.Health.Status}}" lablend-app-1 2>/dev/null || true)
  [ "$s" = healthy ] && break; sleep 3; done
  ~/lablend/scripts/server/dc ps --format "table {{.Service}}\t{{.Status}}\t{{.Ports}}"' | sed 's/^/    /'

log "Checking from the internet: $URL/health"
for i in $(seq 1 20); do
  if out=$(curl -fsS --max-time 5 ${DOMAIN:+--resolve "$DOMAIN:443:$IP"} "$URL/health"); then ok "$out"; break; fi; sleep 3
done
echo
echo "    Open: $URL"
