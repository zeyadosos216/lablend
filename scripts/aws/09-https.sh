#!/usr/bin/env bash
# Phase 7 (R5): stable address + HTTPS for LabLend.
#
#  step 1  bash scripts/aws/09-https.sh
#          allocates an Elastic IP (Name lablend-eip) and attaches it to the host, so
#          the public address no longer changes between Learner Lab sessions; prints it.
#          -> point your DuckDNS name at that IP once (duckdns.org, "current ip").
#  step 2  bash scripts/aws/09-https.sh <name>.duckdns.org
#          checks that the name resolves to the Elastic IP, writes DOMAIN and
#          PUBLIC_BASE_URL=https://<name> to the server .env, moves the app port to
#          the host's loopback (127.0.0.1:8000) and redeploys with Caddy, which gets a
#          Let's Encrypt certificate and redirects HTTP to HTTPS.
#
# No DNS-provider token is needed: with a fixed IP the DNS record never has to change.
set -euo pipefail
source "$(dirname "$0")/config.sh"
cd "$(dirname "$0")/../.."
DOMAIN="${1:-}"
KEY="${SSH_KEY:-$HOME/.ssh/labsuser.pem}"

INSTANCE_ID=$(awsq ec2 describe-instances --filters "$(tag_filter ${PROJECT}-host)" "Name=instance-state-name,Values=running" \
               --query 'Reservations[0].Instances[0].InstanceId' --output text)
[[ "$INSTANCE_ID" != "None" ]] || { echo "No running ${PROJECT}-host - run 03-ec2.sh first"; exit 1; }

log "Elastic IP"
ALLOC=$(awsq ec2 describe-addresses --filters "$(tag_filter ${PROJECT}-eip)" --query 'Addresses[0].AllocationId' --output text)
if [[ "$ALLOC" == "None" ]]; then
  ALLOC=$(awsq ec2 allocate-address --domain vpc --tag-specifications "$(tags elastic-ip ${PROJECT}-eip)" --query AllocationId --output text)
  ok "allocated $ALLOC"
fi
EIP=$(awsq ec2 describe-addresses --allocation-ids "$ALLOC" --query 'Addresses[0].PublicIp' --output text)
ATTACHED=$(awsq ec2 describe-addresses --allocation-ids "$ALLOC" --query 'Addresses[0].InstanceId' --output text)
if [[ "$ATTACHED" != "$INSTANCE_ID" ]]; then
  awsq ec2 associate-address --allocation-id "$ALLOC" --instance-id "$INSTANCE_ID" >/dev/null
  ok "attached to $INSTANCE_ID"
fi
ok "public IP is now fixed: $EIP"

if [[ -z "$DOMAIN" ]]; then
  echo
  echo "    Next: set your DuckDNS name's IP to $EIP, then run:"
  echo "      bash scripts/aws/09-https.sh <name>.duckdns.org"
  exit 0
fi
[[ "$DOMAIN" =~ ^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$ ]] || { echo "Not a valid host name: $DOMAIN"; exit 1; }

log "DNS: $DOMAIN"
# Ask a public resolver (what Let's Encrypt sees), not this computer's DNS cache.
RESOLVED=$(nslookup -type=A "$DOMAIN" 8.8.8.8 2>/dev/null | tr -d '\r' | awk '/^Name:/ {f=1} f && /^Address/ {print $NF; exit}')
RESOLVED=${RESOLVED:-unresolved}
if [[ "$RESOLVED" != "$EIP" ]]; then
  echo "    $DOMAIN resolves to $RESOLVED, not $EIP."
  echo "    Set the IP on duckdns.org (it can take a minute), then run this again."
  exit 1
fi
ok "$DOMAIN -> $EIP"

log "Server configuration for HTTPS"
SSH=(ssh -i "$KEY" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=10 "ec2-user@$EIP")
for i in $(seq 1 20); do "${SSH[@]}" true 2>/dev/null && break; python -c "import time; time.sleep(3)"; done
"${SSH[@]}" "DOMAIN=$DOMAIN bash -s" <<'REMOTE' 2>&1 | grep -vE 'post-quantum|store now|openssh.com/pq'
set -euo pipefail
cd ~/lablend
sudo mkdir -p /data/caddy/data /data/caddy/config
set_env() { if grep -q "^$1=" .env; then sed -i "s#^$1=.*#$1=$2#" .env; else echo "$1=$2" >> .env; fi; }
set_env DOMAIN "$DOMAIN"
set_env PUBLIC_BASE_URL "https://$DOMAIN"
set_env APP_BIND 127.0.0.1
set_env APP_PORT 8000
grep -E '^(DOMAIN|PUBLIC_BASE_URL|APP_BIND|APP_PORT)=' .env | sed 's/^/    /'
REMOTE

bash scripts/aws/04-deploy.sh

log "HTTPS checks"
ok "http://$DOMAIN -> $(curl -s -o "$NULLDEV" -w '%{http_code} %{redirect_url}' --max-time 10 --resolve "$DOMAIN:80:$EIP" "http://$DOMAIN/health" 2>/dev/null || true)"
ok "certificate: $(echo | openssl s_client -connect "$EIP:443" -servername "$DOMAIN" 2>/dev/null | openssl x509 -noout -issuer -enddate 2>/dev/null | tr '\n' ' ')"
