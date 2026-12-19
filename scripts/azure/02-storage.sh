#!/usr/bin/env bash
# Azure bonus - storage account and blob containers. Safe to re-run.
#
#   StorageV2, Standard_LRS, TLS 1.2+, HTTPS only
#   no anonymous (public) blob access, NO shared-key access: every request must be signed
#   by a Microsoft Entra identity (the VM's managed identity, or you with az login);
#   so SAS links can only be user-delegation SAS, signed with a key the identity obtains.
#   blob versioning on + 7-day soft delete (the S3 versioning equivalent)
#   containers: photos (the app), admin-only (the VM must not reach it)
#
# Usage: bash scripts/azure/02-storage.sh
set -euo pipefail
source "$(dirname "$0")/config.sh"

log "Storage account $STORAGE"
if ! exists azq storage account show -g "$RG" -n "$STORAGE"; then
  azq storage account create -g "$RG" -n "$STORAGE" -l "$AZ_LOCATION" --sku Standard_LRS --kind StorageV2 \
    --min-tls-version TLS1_2 --https-only true --allow-blob-public-access false --allow-shared-key-access false \
    --tags "$TAGS" -o none
fi
ok "public blob access off, shared keys off, HTTPS + TLS 1.2 only"

log "Blob versioning and soft delete"
azq storage account blob-service-properties update -g "$RG" --account-name "$STORAGE" \
  --enable-versioning true --enable-delete-retention true --delete-retention-days 7 -o none
ok "versioning on, deleted blobs kept 7 days"

log "Containers (created through Azure Resource Manager: no data-plane key needed)"
for c in "$CONTAINER" "$ADMIN_CONTAINER"; do
  azq storage container-rm create -g "$RG" --storage-account "$STORAGE" -n "$c" --public-access off -o none
  ok "$c (private)"
done

log "Done"
azq storage account show -g "$RG" -n "$STORAGE" \
  --query '{account:name, endpoint:primaryEndpoints.blob, publicBlobAccess:allowBlobPublicAccess, sharedKey:allowSharedKeyAccess, minTls:minimumTlsVersion}' -o table | sed 's/^/    /'
