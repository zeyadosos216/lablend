#!/usr/bin/env bash
# Azure bonus - the Linux VM that runs the Docker Compose stack. Safe to re-run:
# reuses the VM and disks if they exist (and starts the VM if it was deallocated).
#
#   Ubuntu 24.04 LTS, Standard_B2s, public subnet, no NIC-level NSG (the subnet NSG applies)
#   static Standard public IP with a DNS name  <label>.<region>.cloudapp.azure.com (for HTTPS)
#   system-assigned managed identity (the LabRole equivalent: no keys on the VM)
#   OS disk 30 GiB + separate managed data disk lablend-data (StandardSSD, LUN 0) mounted at /data
#   SSH key only (password login disabled); key kept in ~/.ssh/lablend_azure, never committed
#
# Usage: bash scripts/azure/03-vm.sh
set -euo pipefail
source "$(dirname "$0")/config.sh"

log "SSH key"
if [[ ! -f "$SSH_KEY" ]]; then
  ssh-keygen -t ed25519 -N "" -C "lablend-azure" -f "$SSH_KEY" -q
fi
ok "$SSH_KEY (private key stays on this computer)"

log "Static public IP with DNS name"
if ! exists azq network public-ip show -g "$RG" -n "$PIP"; then
  azq network public-ip create -g "$RG" -n "$PIP" --sku Standard --allocation-method Static --version IPv4 \
    --dns-name "$DNS_LABEL" --tags "$TAGS" -o none
fi
ok "$(vm_ip)  $(vm_fqdn)"

log "Managed data disk $DATA_DISK"
if ! exists azq disk show -g "$RG" -n "$DATA_DISK"; then
  azq disk create -g "$RG" -n "$DATA_DISK" --size-gb "$DATA_GB" --sku StandardSSD_LRS --tags "$TAGS" -o none
fi
ok "$DATA_GB GiB StandardSSD_LRS"

log "VM $VM"
if ! exists azq vm show -g "$RG" -n "$VM"; then
  azq vm create -g "$RG" -n "$VM" -l "$AZ_LOCATION" --image Ubuntu2404 --size "$VM_SIZE" \
    --admin-username "$ADMIN_USER" --ssh-key-values "$(cat "$SSH_KEY.pub")" --authentication-type ssh \
    --vnet-name "$VNET" --subnet "$PUBLIC_SUBNET" --public-ip-address "$PIP" --nsg "" \
    --assign-identity "[system]" --attach-data-disks "$DATA_DISK" \
    --os-disk-size-gb 30 --storage-sku StandardSSD_LRS \
    --custom-data "$(dirname "$0")/vm-cloud-init.sh" --tags "$TAGS" -o none
  ok "created"
else
  STATE=$(azq vm get-instance-view -g "$RG" -n "$VM" --query "instanceView.statuses[?starts_with(code,'PowerState')].code | [0]" -o tsv)
  [[ "$STATE" == "PowerState/running" ]] || { azq vm start -g "$RG" -n "$VM" -o none; ok "started (was $STATE)"; }
fi
azq vm show -g "$RG" -n "$VM" -d \
  --query '{vm:name, size:hardwareProfile.vmSize, state:powerState, publicIp:publicIps, fqdn:fqdns, identity:identity.type}' -o table | sed 's/^/    /'

log "Waiting for first-boot bootstrap (Docker + /data)"
for i in $(seq 1 40); do remote true >/dev/null 2>&1 && break; sleep 5; done
remote 'for i in $(seq 1 120); do
  grep -q LABLEND_BOOTSTRAP_DONE /var/log/lablend-bootstrap.log 2>/dev/null && exit 0; sleep 5; done
  echo "bootstrap did not finish:"; sudo tail -20 /var/log/lablend-bootstrap.log; exit 1'
remote 'docker --version; docker compose version; findmnt -no SOURCE,SIZE,FSTYPE /data' | sed 's/^/    /'
ok "ready - next: 04-rbac.sh, then 05-deploy.sh"
