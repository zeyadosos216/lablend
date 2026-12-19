#!/usr/bin/env bash
# Shared settings for the LabLend Azure scripts (Azure bonus), sourced by every script.
# Works in Git Bash on Windows, macOS/Linux terminals and Azure Cloud Shell.
# Sign in first:  az login   (and, with several subscriptions, az account set -s <name>)

export AZ_LOCATION="${AZ_LOCATION:-denmarkeast}"  # Azure for Students allows 5 EU regions; only denmarkeast offers B-series to us
export MSYS_NO_PATHCONV=1    # Git Bash: keep /subscriptions/... resource ids as they are
export AZURE_CORE_ONLY_SHOW_ERRORS=1

# Windows: find the Azure CLI even if this terminal was opened before it was installed.
if ! command -v az >/dev/null 2>&1 && [[ -x "/c/Program Files/Microsoft SDKs/Azure/CLI2/wbin/az" ]]; then
  export PATH="/c/Program Files/Microsoft SDKs/Azure/CLI2/wbin:$PATH"
fi
command -v az >/dev/null 2>&1 || { echo "Azure CLI not found - install it first"; exit 1; }

# Azure CLI on Windows prints CRLF line endings; strip them so values compare cleanly.
azq() { az "$@" | tr -d '\r'; }
azq account show --query id -o tsv >/dev/null 2>&1 || { echo "Not signed in - run: az login"; exit 1; }

PROJECT="lablend"
SUB_ID=$(azq account show --query id -o tsv)
SUFFIX=$(echo "${SUB_ID//-/}" | cut -c1-8)        # makes global names unique per subscription
RG="${PROJECT}-rg"
TAGS="project=$PROJECT"

VNET="${PROJECT}-vnet";            VNET_CIDR="10.20.0.0/16"
PUBLIC_SUBNET="${PROJECT}-public"; PUBLIC_CIDR="10.20.1.0/24"
PRIVATE_SUBNET="${PROJECT}-private"; PRIVATE_CIDR="10.20.2.0/24"
WEB_NSG="${PROJECT}-web-nsg";      PRIVATE_NSG="${PROJECT}-private-nsg"

VM="${PROJECT}-vm";  VM_SIZE="${VM_SIZE:-Standard_B2s}";  ADMIN_USER="azureuser"
PIP="${PROJECT}-pip"; DNS_LABEL="${PROJECT}-${SUFFIX}"   # -> <label>.<region>.cloudapp.azure.com
DATA_DISK="${PROJECT}-data"; DATA_GB="${DATA_GB:-16}"
SSH_KEY="${AZ_SSH_KEY:-$HOME/.ssh/lablend_azure}"

STORAGE="${PROJECT}${SUFFIX}"      # storage account: 3-24 lowercase letters/digits, globally unique
CONTAINER="photos"                 # the app's photos and reports (the VM may read/write here)
ADMIN_CONTAINER="admin-only"       # a second container the VM must NOT be able to read (RBAC deny test)

log() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
ok()  { printf '    \033[32m✓\033[0m %s\n' "$*"; }
exists() { "$@" >/dev/null 2>&1; }
vm_ip()   { azq network public-ip show -g "$RG" -n "$PIP" --query ipAddress -o tsv; }
vm_fqdn() { azq network public-ip show -g "$RG" -n "$PIP" --query dnsSettings.fqdn -o tsv; }
remote()  { ssh -i "$SSH_KEY" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=10 "$ADMIN_USER@$(vm_ip)" "$@" 2>&1 \
              | { grep -vE 'post-quantum|store now|openssh.com/pq' || true; }; }
NULLDEV=/dev/null; [[ "${OSTYPE:-}" == msys* || "${OSTYPE:-}" == cygwin* ]] && NULLDEV=NUL
