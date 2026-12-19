#!/usr/bin/env bash
# Azure bonus - evidence for networking, RBAC and storage; writes docs/azure/evidence/azure-checks.md.
# Read-only, except for test blobs under rbac-test/ and cli-test/ in the photos container.
#
#   N  network: HTTPS allowed from the internet; PostgreSQL 5432, app 8000 and MCP 8001 blocked
#   R  RBAC (from inside the app container, as the VM's managed identity):
#        allowed  write + read a blob in "photos"
#        denied   list the "admin-only" container  (data plane, 403)
#        denied   read the VM's own ARM resource    (management plane, 403)
#   S  storage: versioning (two uploads = two versions), user-delegation SAS works, the same URL
#      without SAS is refused, an expired SAS is refused
#
# Usage: bash scripts/azure/07-inspect.sh
set -euo pipefail
source "$(dirname "$0")/config.sh"
cd "$(dirname "$0")/../.."
OUT="docs/azure/evidence/azure-checks.md"; mkdir -p "$(dirname "$OUT")"
IP=$(vm_ip); FQDN=$(vm_fqdn)
COMPOSE="~/lablend/scripts/server/dc"
md() { printf '\n```%s\n%s\n```\n' "${2:-text}" "$1"; }
redact() { sed -E 's/(sig=)[^&"]+/\1<redacted>/g; s#/subscriptions/[0-9a-f-]{36}#/subscriptions/<sub>#g'; }
code() { curl -s -o "$NULLDEV" -w '%{http_code}' --max-time 10 "$@" || true; }
port() { timeout 6 bash -c "echo > /dev/tcp/$IP/$1" 2>/dev/null && echo "OPEN" || echo "blocked (no answer in 6 s)"; }

# ---- N: network ------------------------------------------------------------------------
log "N: network paths from this computer"
N_HTTPS=$(code "https://$FQDN/health"); N_HTTP=$(code "http://$FQDN/health")
N_5432=$(port 5432); N_8000=$(port 8000); N_8001=$(port 8001)
ok "https 443 -> $N_HTTPS | http 80 -> $N_HTTP (redirect) | 5432 $N_5432 | 8000 $N_8000 | 8001 $N_8001"
NSG_RULES=$(azq network nsg rule list -g "$RG" --nsg-name "$WEB_NSG" --include-default \
  --query 'sort_by([], &priority)[].{priority:priority, name:name, access:access, port:destinationPortRange, source:sourceAddressPrefix}' -o table)
SUBNETS=$(azq network vnet subnet list -g "$RG" --vnet-name "$VNET" \
  --query '[].{subnet:name, cidr:addressPrefix, defaultOutbound:defaultOutboundAccess, nsg:networkSecurityGroup.id}' -o table | redact \
  | sed -E 's#/subscriptions/<sub>/resourceGroups/[^ ]*/networkSecurityGroups/##')
LISTEN=$(remote "sudo ss -tlnp | awk 'NR==1 || /:(22|80|443|5432|8000|8001) /' | awk '{print \$4, \$6}'")

# ---- R: RBAC ---------------------------------------------------------------------------
log "R: RBAC as the VM's managed identity (retries while new role assignments propagate)"
PY=$(cat <<'PYEOF'
import os, json, urllib.request, urllib.error
from azure.identity import ManagedIdentityCredential
from azure.storage.blob import BlobServiceClient
from azure.core.exceptions import HttpResponseError
cred = ManagedIdentityCredential()
svc = BlobServiceClient(os.environ["AZURE_STORAGE_ACCOUNT_URL"], credential=cred)
def attempt(label, fn):
    try:
        print(f"{label}: ALLOWED - {fn()}")
    except HttpResponseError as e:
        print(f"{label}: DENIED - HTTP {e.status_code} {e.error_code}")
def write_read():
    b = svc.get_blob_client(os.environ.get("AZURE_STORAGE_CONTAINER", "photos"), "rbac-test/allowed.txt")
    b.upload_blob(b"written by the VM managed identity", overwrite=True)
    return "wrote and read back: " + b.download_blob().readall().decode()
attempt("photos container, write + read a blob", write_read)
attempt("admin-only container, list blobs", lambda: [x.name for x in svc.get_container_client("admin-only").list_blobs()])
# Management plane: the identity has no Azure Resource Manager role at all.
tok = cred.get_token("https://management.azure.com/.default").token
meta = json.load(urllib.request.urlopen(urllib.request.Request(
    "http://169.254.169.254/metadata/instance/compute?api-version=2021-02-01", headers={"Metadata": "true"}), timeout=5))
url = f"https://management.azure.com{meta['resourceId']}?api-version=2024-07-01"
try:
    urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}"}), timeout=10)
    print("read its own VM resource (ARM): ALLOWED")
except urllib.error.HTTPError as e:
    print(f"read its own VM resource (ARM): DENIED - HTTP {e.code} {json.load(e).get('error', {}).get('code')}")
PYEOF
)
for i in $(seq 1 20); do
  R_LOG=$(printf '%s\n' "$PY" | remote "$COMPOSE exec -T app python -")
  grep -q "write + read a blob: ALLOWED" <<<"$R_LOG" && break
  echo "    role assignment not active yet, retrying in 15 s"; sleep 15
done
echo "$R_LOG" | sed 's/^/    /'
ROLES=$(azq role assignment list --assignee "$(azq vm show -g "$RG" -n "$VM" --query identity.principalId -o tsv)" --all \
  --query '[].{role:roleDefinitionName, scope:scope}' -o table | sed -E 's#/subscriptions/[^ ]*/providers/#.../providers/#')

# ---- S: storage ------------------------------------------------------------------------
log "S: blob versioning and SAS (as you, signed in with az login)"
TMP=$(mktemp -d); KEY="cli-test/hello.txt"
winpath() { command -v cygpath >/dev/null && cygpath -w "$1" || echo "$1"; }   # Windows az.exe cannot read /tmp/...
for v in 1 2; do
  echo "LabLend Azure check, version $v, $(date -u +%FT%TZ)" > "$TMP/hello.txt"
  azq storage blob upload --auth-mode login --account-name "$STORAGE" -c "$CONTAINER" -n "$KEY" -f "$(winpath "$TMP/hello.txt")" --overwrite -o none
done
VERSIONS=$(azq storage blob list --auth-mode login --account-name "$STORAGE" -c "$CONTAINER" --prefix "$KEY" --include v \
  --query '[].{name:name, versionId:versionId, isCurrent:isCurrentVersion, size:properties.contentLength}' -o table)
ok "$(grep -c "$KEY" <<<"$VERSIONS") versions of $KEY"
in5=$(date -u -d '+5 minutes' +%Y-%m-%dT%H:%M:%SZ); in60s=$(date -u -d '+60 seconds' +%Y-%m-%dT%H:%M:%SZ)
SAS_URL=$(azq storage blob generate-sas --auth-mode login --as-user --account-name "$STORAGE" -c "$CONTAINER" -n "$KEY" \
  --permissions r --expiry "$in5" --https-only --full-uri -o tsv)
SHORT_URL=$(azq storage blob generate-sas --auth-mode login --as-user --account-name "$STORAGE" -c "$CONTAINER" -n "$KEY" \
  --permissions r --expiry "$in60s" --https-only --full-uri -o tsv)   # valid for 60 s
PLAIN="${SAS_URL%%\?*}"
S_OK=$(code "$SAS_URL"); S_BODY=$(curl -s --max-time 10 "$SAS_URL")
S_PLAIN=$(code "$PLAIN"); S_TAMPER=$(code "${SAS_URL/sp=r/sp=rw}"); S_SHORT1=$(code "$SHORT_URL")
while [[ $(date -u +%s) -le $(( $(date -u -d "$in60s" +%s) + 20 )) ]]; do sleep 5; done   # past expiry (+20 s clock margin)
S_OLD=$(code "$SHORT_URL")
ok "SAS -> $S_OK | no SAS -> $S_PLAIN | 60-s SAS before expiry -> $S_SHORT1, after -> $S_OLD | SAS with edited permissions -> $S_TAMPER"
rm -rf "$TMP"

# ---- report ----------------------------------------------------------------------------
{
  echo "# Azure checks: network, RBAC, storage"
  echo
  echo "**Type of evidence:** measured. Generated by \`scripts/azure/07-inspect.sh\` on $(date '+%Y-%m-%d %H:%M'). VM \`$VM\` at \`$FQDN\` ($AZ_LOCATION)."
  echo
  echo "## Network: 1 allowed, 3 blocked paths (from the internet)"
  echo
  echo "| Path | Result | Why |"
  echo "|---|---|---|"
  echo "| HTTPS 443 → Caddy → app | **$N_HTTPS** | NSG rule allow-https; Caddy terminates TLS (Let's Encrypt for the Azure DNS name) |"
  echo "| HTTP 80 | $N_HTTP | only used for the certificate challenge and a redirect to HTTPS |"
  echo "| PostgreSQL 5432 | **$N_5432** | no NSG rule, and the db container publishes no port at all |"
  echo "| App 8000 | **$N_8000** | no NSG rule; bound to 127.0.0.1 on the VM |"
  echo "| MCP 8001 | **$N_8001** | no NSG rule; bound to 127.0.0.1 on the VM |"
  echo
  echo "NSG \`$WEB_NSG\` on the public subnet, including Azure's default rules (DenyAllInBound at 65500 closes everything not allowed above it):"
  md "$NSG_RULES"
  echo "Subnets:"
  md "$SUBNETS"
  echo "Listening sockets on the VM: only SSH (22, NSG: admin IP only) and Caddy (80, 443) listen on all interfaces; the app and MCP server listen on 127.0.0.1 only, PostgreSQL on no host port at all:"
  md "$LISTEN"
  echo
  echo "## RBAC: least privilege for the VM's managed identity"
  echo
  echo "Role assignments of the identity, at every scope (nothing on the subscription, resource group or VM):"
  md "$ROLES"
  echo "Run inside the app container, authenticated only by the managed identity:"
  md "$R_LOG"
  echo
  echo "## Storage: versioning and SAS"
  echo
  echo "Every upload to the same blob name keeps the previous content as a version (blob versioning; this run uploaded twice):"
  md "$VERSIONS"
  echo "| Request | HTTP status |"
  echo "|---|---|"
  echo "| user-delegation SAS (read, 5 min, HTTPS only) | **$S_OK** — body: \`$S_BODY\` |"
  echo "| same URL without the SAS | **$S_PLAIN** (no anonymous access) |"
  echo "| SAS valid for 60 s, used straight away | **$S_SHORT1** |"
  echo "| the same 60-s SAS, used again after it expired | **$S_OLD** |"
  echo "| SAS with \`sp=r\` edited to \`sp=rw\` (signature no longer matches) | **$S_TAMPER** |"
  echo
  echo "SAS URL used (signature redacted): \`$(echo "$SAS_URL" | redact)\`"
} > "$OUT"
ok "wrote $OUT"
