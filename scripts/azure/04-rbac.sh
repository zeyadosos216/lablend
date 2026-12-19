#!/usr/bin/env bash
# Azure bonus - RBAC on least privilege. Safe to re-run.
#
#   VM managed identity:
#     Storage Blob Data Contributor  scope: the "photos" CONTAINER only (read/write/list blobs there)
#     Storage Blob Delegator         scope: the storage account (only lets it obtain a user-delegation
#                                     key to sign SAS links; the SAS can never grant more than the
#                                     identity's own data rights)
#     nothing else: no role on the subscription, resource group, VM, network or the admin-only container
#   You (the signed-in admin):
#     Storage Blob Data Contributor  scope: the storage account, for the CLI upload/list/SAS checks
#     (Owner/Contributor manage resources but carry no blob DATA rights; shared keys are disabled)
#
# Role assignments take up to a few minutes to take effect.
# Usage: bash scripts/azure/04-rbac.sh
set -euo pipefail
source "$(dirname "$0")/config.sh"

SA_ID=$(azq storage account show -g "$RG" -n "$STORAGE" --query id -o tsv)
CONTAINER_SCOPE="$SA_ID/blobServices/default/containers/$CONTAINER"
VM_PID=$(azq vm show -g "$RG" -n "$VM" --query identity.principalId -o tsv)
ME=$(azq ad signed-in-user show --query id -o tsv)

assign() {  # principal-id principal-type role scope label
  if [[ -z "$(azq role assignment list --assignee "$1" --role "$3" --scope "$4" --query '[0].id' -o tsv)" ]]; then
    azq role assignment create --assignee-object-id "$1" --assignee-principal-type "$2" --role "$3" --scope "$4" -o none
  fi
  ok "$5: $3 @ ${4##*/providers/}"
}
log "Role assignments"
assign "$VM_PID" ServicePrincipal "Storage Blob Data Contributor" "$CONTAINER_SCOPE" "VM identity"
assign "$VM_PID" ServicePrincipal "Storage Blob Delegator"        "$SA_ID"           "VM identity"
assign "$ME"     User             "Storage Blob Data Contributor" "$SA_ID"           "admin (you)"

log "Everything the VM identity can do, at any scope"
azq role assignment list --assignee "$VM_PID" --all --query '[].{role:roleDefinitionName, scope:scope}' -o table \
  | sed -E 's#/subscriptions/[^ ]*/providers/##; s/^/    /'
