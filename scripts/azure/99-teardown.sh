#!/usr/bin/env bash
# Azure bonus - delete EVERYTHING the Azure scripts created: the whole resource group
# lablend-rg (VM, disks, snapshots, public IP, VNet, NSGs, storage account and all blobs).
# Role assignments scoped to those resources go with them. This cannot be undone.
#
# Usage: bash scripts/azure/99-teardown.sh
set -euo pipefail
source "$(dirname "$0")/config.sh"

exists azq group show -n "$RG" || { echo "$RG does not exist - nothing to delete"; exit 0; }
log "Resources in $RG"
azq resource list -g "$RG" --query '[].{name:name, type:type}' -o table | sed 's/^/    /'
echo
read -r -p "Type the resource group name ($RG) to delete all of it: " answer
[[ "$answer" == "$RG" ]] || { echo "Cancelled."; exit 1; }
azq group delete -n "$RG" --yes
ok "$RG deleted"
azq group list --query "[?tags.project=='$PROJECT'].name" -o tsv | grep -q . && echo "    (other $PROJECT groups still exist)" || ok "no $PROJECT resources left"
