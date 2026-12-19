#!/usr/bin/env bash
# Azure bonus - networking and security. Safe to re-run (also refreshes the SSH rule
# when your public IP changes).
#
#   resource group lablend-rg
#   └─ VNet lablend-vnet 10.20.0.0/16
#      ├─ public subnet  10.20.1.0/24  + NSG lablend-web-nsg: 443 + 80 from Internet, 22 from the admin IP /32
#      └─ private subnet 10.20.2.0/24  + NSG lablend-private-nsg: nothing from the Internet,
#                                        no default outbound access (no public IPs, no NAT)
#   Everything else inbound is denied by the NSG's default DenyAllInBound rule.
#
# Usage: bash scripts/azure/01-network.sh        (ADMIN_IP=a.b.c.d to override the detected IP)
set -euo pipefail
source "$(dirname "$0")/config.sh"

ADMIN_IP="${ADMIN_IP:-$(curl -fsS https://checkip.amazonaws.com | tr -d '[:space:]')}"
[[ "$ADMIN_IP" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Could not detect admin IP"; exit 1; }

log "Resource group $RG ($AZ_LOCATION)"
azq group create -n "$RG" -l "$AZ_LOCATION" --tags "$TAGS" -o none; ok "ready"

log "Network security groups"
azq network nsg create -g "$RG" -n "$WEB_NSG" --tags "$TAGS" -o none
rule() {  # name priority port source description
  azq network nsg rule create -g "$RG" --nsg-name "$WEB_NSG" -n "$1" --priority "$2" --direction Inbound \
    --access Allow --protocol Tcp --destination-port-ranges "$3" --source-address-prefixes "$4" --description "$5" -o none
  ok "allow tcp/$3 from $4 ($5)"
}
rule allow-https 100 443 Internet "HTTPS"
rule allow-http  110 80  Internet "HTTP: certificate issuance and redirect to HTTPS"
rule allow-ssh   120 22  "${ADMIN_IP}/32" "SSH from the admin IP only"
azq network nsg create -g "$RG" -n "$PRIVATE_NSG" --tags "$TAGS" -o none
azq network nsg rule create -g "$RG" --nsg-name "$PRIVATE_NSG" -n deny-internet-inbound --priority 4000 --direction Inbound \
  --access Deny --protocol '*' --destination-port-ranges '*' --source-address-prefixes Internet \
  --description "Private subnet: nothing from the Internet" -o none
ok "$PRIVATE_NSG: deny all from Internet"

log "Virtual network $VNET"
if ! exists azq network vnet show -g "$RG" -n "$VNET"; then
  azq network vnet create -g "$RG" -n "$VNET" --address-prefixes "$VNET_CIDR" --tags "$TAGS" -o none
fi
if ! exists azq network vnet subnet show -g "$RG" --vnet-name "$VNET" -n "$PUBLIC_SUBNET"; then
  azq network vnet subnet create -g "$RG" --vnet-name "$VNET" -n "$PUBLIC_SUBNET" \
    --address-prefixes "$PUBLIC_CIDR" --network-security-group "$WEB_NSG" -o none
fi
if ! exists azq network vnet subnet show -g "$RG" --vnet-name "$VNET" -n "$PRIVATE_SUBNET"; then
  azq network vnet subnet create -g "$RG" --vnet-name "$VNET" -n "$PRIVATE_SUBNET" \
    --address-prefixes "$PRIVATE_CIDR" --network-security-group "$PRIVATE_NSG" --default-outbound-access false -o none
fi
ok "$PUBLIC_SUBNET $PUBLIC_CIDR -> $WEB_NSG"
ok "$PRIVATE_SUBNET $PRIVATE_CIDR -> $PRIVATE_NSG (default outbound access off)"

log "Done"
azq network vnet subnet list -g "$RG" --vnet-name "$VNET" \
  --query '[].{subnet:name, cidr:addressPrefix, nsg:networkSecurityGroup.id, defaultOutbound:defaultOutboundAccess}' -o table \
  | sed -E 's#/subscriptions/[^ ]*/networkSecurityGroups/##; s/^/    /'
