#!/usr/bin/env bash
# Azure bonus - deploy the committed version of LabLend to the Azure VM. Safe to re-run.
#
#  1. copies the repository at HEAD (git archive) to ~/lablend on the VM
#  2. creates ~/lablend/.env ON THE VM with fresh random secrets (first deploy only;
#     secrets never leave the VM and are never committed): STORAGE_BACKEND=azure,
#     the storage account URL, and DOMAIN = the VM's Azure DNS name (so Caddy gets a
#     Let's Encrypt certificate and serves HTTPS on 443)
#  3. docker compose up -d --build via scripts/server/dc (compose.yaml + compose.azure.yaml
#     + compose.https.yaml)
#  4. checks /health from this computer, over the internet
#
# Usage: bash scripts/azure/05-deploy.sh
set -euo pipefail
source "$(dirname "$0")/config.sh"
cd "$(dirname "$0")/../.."

IP=$(vm_ip); FQDN=$(vm_fqdn)
[[ -n "$IP" ]] || { echo "No public IP - run 03-vm.sh first"; exit 1; }
BLOB_URL=$(azq storage account show -g "$RG" -n "$STORAGE" --query primaryEndpoints.blob -o tsv)
if [[ -n "$(git status --porcelain)" ]]; then
  echo "Note: uncommitted changes are NOT deployed (deploying $(git rev-parse --short HEAD))."
fi

log "Copying LabLend $(git rev-parse --short HEAD) to $VM ($IP)"
git archive --format=tar HEAD | remote 'mkdir -p ~/lablend && tar -x -C ~/lablend'
ok "code in ~/lablend"

log "Server configuration (.env)"
remote "FQDN=$FQDN BLOB_URL=$BLOB_URL CONTAINER=$CONTAINER bash -s" <<'REMOTE'
set -euo pipefail
cd ~/lablend
if [[ ! -f .env ]]; then
  umask 077
  cat > .env <<EOF
# Generated on the VM by scripts/azure/05-deploy.sh. Never commit this file.
POSTGRES_DB=lablend
POSTGRES_USER=lablend
POSTGRES_PASSWORD=$(openssl rand -hex 24)
SECRET_KEY=$(openssl rand -hex 32)
APP_TIMEZONE=Africa/Cairo
PUBLIC_BASE_URL=https://$FQDN
APP_BIND=127.0.0.1
APP_PORT=8000
DOMAIN=$FQDN
STORAGE_BACKEND=azure
AZURE_STORAGE_ACCOUNT_URL=$BLOB_URL
AZURE_STORAGE_CONTAINER=$CONTAINER
PRESIGN_SECONDS=300
SEED_DEMO_DATA=true
DEMO_PASSWORD=Lab-$(openssl rand -hex 8)
EOF
  echo "    ✓ created .env with random secrets (mode 600)"
else
  echo "    ✓ .env exists (secrets kept)"
fi
chmod +x scripts/server/dc
REMOTE

log "Starting containers (build on the VM)"
remote '~/lablend/scripts/server/dc up -d --build --remove-orphans 2>&1 | tail -5'
remote '~/lablend/scripts/server/dc exec -T caddy caddy reload --config /etc/caddy/Caddyfile --adapter caddyfile 2>&1 | tail -1' \
  | sed 's/^/    caddy: /' || true
remote 'for i in $(seq 1 40); do
  s=$(docker inspect -f "{{.State.Health.Status}}" lablend-app-1 2>/dev/null || true)
  [ "$s" = healthy ] && break; sleep 3; done
  ~/lablend/scripts/server/dc ps --format "table {{.Service}}\t{{.Status}}\t{{.Ports}}"' | sed 's/^/    /'

log "Checking from the internet: https://$FQDN/health"
for i in $(seq 1 30); do
  if out=$(curl -fsS --max-time 5 "https://$FQDN/health"); then ok "$out"; break; fi; sleep 4
done
echo
echo "    Open: https://$FQDN"
