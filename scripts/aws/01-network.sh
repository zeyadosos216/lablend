#!/usr/bin/env bash
# Phase 4 (R2 VPC, R7 AWS CLI): create the LabLend network. Safe to re-run:
# every step looks for the existing resource (by Name tag) before creating it.
#
#   VPC 10.0.0.0/16
#   ├─ public subnet  10.0.1.0/24  → route 0.0.0.0/0 via Internet Gateway (EC2 host)
#   ├─ private subnet 10.0.2.0/24  → local routes only, no IGW, no NAT
#   └─ security group lablend-web-sg: 443 + 80 from anywhere, 22 from the admin IP /32 only
#
# Usage:  bash scripts/aws/01-network.sh            (admin IP auto-detected)
#         ADMIN_IP=203.0.113.7 bash scripts/aws/01-network.sh
set -euo pipefail
source "$(dirname "$0")/config.sh"

log "Checking AWS identity"
awsq sts get-caller-identity --query '[Account, Arn]' --output text | sed 's/^/    /'

ADMIN_IP="${ADMIN_IP:-$(curl -fsS https://checkip.amazonaws.com | tr -d '[:space:]')}"
[[ "$ADMIN_IP" =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]] || { echo "Could not detect admin IP"; exit 1; }
ok "admin IP for SSH: ${ADMIN_IP}/32"

# --- VPC --------------------------------------------------------------------------
log "VPC ${PROJECT}-vpc (${VPC_CIDR})"
VPC_ID=$(awsq ec2 describe-vpcs --filters "$(tag_filter ${PROJECT}-vpc)" --query 'Vpcs[0].VpcId' --output text)
if [[ "$VPC_ID" == "None" ]]; then
  VPC_ID=$(awsq ec2 create-vpc --cidr-block "$VPC_CIDR" --tag-specifications "$(tags vpc ${PROJECT}-vpc)" --query 'Vpc.VpcId' --output text)
  awsq ec2 wait vpc-available --vpc-ids "$VPC_ID"
  ok "created $VPC_ID"
else ok "exists $VPC_ID"; fi
awsq ec2 modify-vpc-attribute --vpc-id "$VPC_ID" --enable-dns-support '{"Value":true}'
awsq ec2 modify-vpc-attribute --vpc-id "$VPC_ID" --enable-dns-hostnames '{"Value":true}'

# --- Internet Gateway -------------------------------------------------------------
log "Internet Gateway ${PROJECT}-igw"
IGW_ID=$(awsq ec2 describe-internet-gateways --filters "$(tag_filter ${PROJECT}-igw)" --query 'InternetGateways[0].InternetGatewayId' --output text)
if [[ "$IGW_ID" == "None" ]]; then
  IGW_ID=$(awsq ec2 create-internet-gateway --tag-specifications "$(tags internet-gateway ${PROJECT}-igw)" --query 'InternetGateway.InternetGatewayId' --output text)
  ok "created $IGW_ID"
else ok "exists $IGW_ID"; fi
ATTACHED=$(awsq ec2 describe-internet-gateways --internet-gateway-ids "$IGW_ID" --query 'InternetGateways[0].Attachments[0].VpcId' --output text)
if [[ "$ATTACHED" != "$VPC_ID" ]]; then
  awsq ec2 attach-internet-gateway --internet-gateway-id "$IGW_ID" --vpc-id "$VPC_ID"
  ok "attached to $VPC_ID"
else ok "attached to $VPC_ID"; fi

# --- Subnets ------------------------------------------------------------------------
make_subnet() {  # name cidr
  local id
  id=$(awsq ec2 describe-subnets --filters "$(tag_filter "$1")" "Name=vpc-id,Values=$VPC_ID" --query 'Subnets[0].SubnetId' --output text)
  if [[ "$id" == "None" ]]; then
    id=$(awsq ec2 create-subnet --vpc-id "$VPC_ID" --cidr-block "$2" --availability-zone "$AZ" \
          --tag-specifications "$(tags subnet "$1")" --query 'Subnet.SubnetId' --output text)
    ok "created $1 $id ($2, $AZ)" >&2
  else ok "exists $1 $id ($2)" >&2; fi
  echo "$id"
}
log "Subnets"
PUBLIC_SUBNET=$(make_subnet "${PROJECT}-public-subnet" "$PUBLIC_CIDR")
PRIVATE_SUBNET=$(make_subnet "${PROJECT}-private-subnet" "$PRIVATE_CIDR")
awsq ec2 modify-subnet-attribute --subnet-id "$PUBLIC_SUBNET" --map-public-ip-on-launch
awsq ec2 modify-subnet-attribute --subnet-id "$PRIVATE_SUBNET" --no-map-public-ip-on-launch

# --- Route tables ---------------------------------------------------------------------
make_rtb() {  # name subnet
  local id assoc
  id=$(awsq ec2 describe-route-tables --filters "$(tag_filter "$1")" "Name=vpc-id,Values=$VPC_ID" --query 'RouteTables[0].RouteTableId' --output text)
  if [[ "$id" == "None" ]]; then
    id=$(awsq ec2 create-route-table --vpc-id "$VPC_ID" --tag-specifications "$(tags route-table "$1")" --query 'RouteTable.RouteTableId' --output text)
    ok "created $1 $id" >&2
  else ok "exists $1 $id" >&2; fi
  assoc=$(awsq ec2 describe-route-tables --route-table-ids "$id" \
            --query "RouteTables[0].Associations[?SubnetId=='$2'].RouteTableAssociationId | [0]" --output text)
  if [[ "$assoc" == "None" || -z "$assoc" ]]; then
    awsq ec2 associate-route-table --route-table-id "$id" --subnet-id "$2" >/dev/null
    ok "associated with $2" >&2
  fi
  echo "$id"
}
log "Route tables"
PUBLIC_RTB=$(make_rtb "${PROJECT}-public-rt" "$PUBLIC_SUBNET")
if ! awsq ec2 describe-route-tables --route-table-ids "$PUBLIC_RTB" \
      --query "RouteTables[0].Routes[?DestinationCidrBlock=='0.0.0.0/0'].GatewayId" --output text | grep -q "$IGW_ID"; then
  awsq ec2 create-route --route-table-id "$PUBLIC_RTB" --destination-cidr-block 0.0.0.0/0 --gateway-id "$IGW_ID" >/dev/null
fi
ok "public route 0.0.0.0/0 → $IGW_ID"
PRIVATE_RTB=$(make_rtb "${PROJECT}-private-rt" "$PRIVATE_SUBNET")
ok "private route table has local routes only (no IGW, no NAT)"

# --- Security group ---------------------------------------------------------------------
log "Security group ${SG_NAME}"
SG_ID=$(awsq ec2 describe-security-groups --filters "Name=group-name,Values=$SG_NAME" "Name=vpc-id,Values=$VPC_ID" --query 'SecurityGroups[0].GroupId' --output text)
if [[ "$SG_ID" == "None" ]]; then
  SG_ID=$(awsq ec2 create-security-group --group-name "$SG_NAME" --vpc-id "$VPC_ID" \
          --description "LabLend web host: HTTPS/HTTP public, SSH from admin IP only" \
          --tag-specifications "$(tags security-group "$SG_NAME")" --query 'GroupId' --output text)
  ok "created $SG_ID"
else ok "exists $SG_ID"; fi

allow() {  # port cidr description
  if ! awsq ec2 describe-security-groups --group-ids "$SG_ID" \
        --query "SecurityGroups[0].IpPermissions[?FromPort==\`$1\`].IpRanges[].CidrIp" --output text | grep -qw "$2"; then
    awsq ec2 authorize-security-group-ingress --group-id "$SG_ID" \
      --ip-permissions "IpProtocol=tcp,FromPort=$1,ToPort=$1,IpRanges=[{CidrIp=$2,Description=\"$3\"}]" >/dev/null
  fi
  ok "allow tcp/$1 from $2 ($3)"
}
allow 443 0.0.0.0/0 "HTTPS"
allow 80 0.0.0.0/0 "HTTP: certificate issuance and redirect to HTTPS"
# Remove SSH rules for old admin IPs (home IPs change), then allow the current one.
for old in $(awsq ec2 describe-security-groups --group-ids "$SG_ID" \
               --query "SecurityGroups[0].IpPermissions[?FromPort==\`22\`].IpRanges[].CidrIp" --output text); do
  if [[ "$old" != "${ADMIN_IP}/32" ]]; then
    awsq ec2 revoke-security-group-ingress --group-id "$SG_ID" --protocol tcp --port 22 --cidr "$old" >/dev/null
    ok "removed old SSH rule $old"
  fi
done
allow 22 "${ADMIN_IP}/32" "SSH from admin IP only"

log "Done"
cat <<EOF
    VPC_ID=$VPC_ID
    IGW_ID=$IGW_ID
    PUBLIC_SUBNET=$PUBLIC_SUBNET
    PRIVATE_SUBNET=$PRIVATE_SUBNET
    PUBLIC_RTB=$PUBLIC_RTB
    PRIVATE_RTB=$PRIVATE_RTB
    SG_ID=$SG_ID
EOF
