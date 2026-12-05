#!/usr/bin/env bash
# Phase 4 evidence (R2, R7): read the LabLend network back from AWS and write
# docs/evidence/aws-network.md. The admin IP is partly masked before saving.
set -euo pipefail
source "$(dirname "$0")/config.sh"
OUT="$(dirname "$0")/../../docs/evidence/aws-network.md"

VPC_ID=$(awsq ec2 describe-vpcs --filters "$(tag_filter ${PROJECT}-vpc)" --query 'Vpcs[0].VpcId' --output text)
[[ "$VPC_ID" != "None" ]] || { echo "No ${PROJECT}-vpc found - run 01-network.sh first"; exit 1; }
mask() { sed -E 's/([0-9]+\.[0-9]+)\.[0-9]+\.[0-9]+\/32/\1.x.x\/32/g'; }
section() {  # title, command...
  local title="$1"; shift
  printf '\n### %s\n\n```\n$ aws %s\n' "$title" "$*"
  awsq "$@" | mask
  printf '```\n'
}

{
  echo "# AWS network (R2 VPC, R7 AWS CLI)"
  echo
  echo "**Type of evidence:** measured. Created by \`scripts/aws/01-network.sh\`, read back by \`scripts/aws/02-inspect-network.sh\` on $(date '+%Y-%m-%d %H:%M') (region ${AWS_REGION}). The admin IP is partly masked."
  echo
  echo "| Element | Design |"
  echo "|---|---|"
  echo "| VPC | ${VPC_CIDR}, DNS hostnames on |"
  echo "| Public subnet | ${PUBLIC_CIDR} in ${AZ}; route 0.0.0.0/0 → Internet Gateway; public IP on launch |"
  echo "| Private subnet | ${PRIVATE_CIDR} in ${AZ}; local route only (no Internet Gateway, no NAT Gateway) |"
  echo "| Security group | 443 and 80 from anywhere; 22 from the admin IP /32 only; no database port |"

  section "VPC" ec2 describe-vpcs --vpc-ids "$VPC_ID" \
    --query 'Vpcs[].{VpcId:VpcId,Cidr:CidrBlock,State:State,Name:Tags[?Key==`Name`]|[0].Value}' --output table
  section "Subnets" ec2 describe-subnets --filters "Name=vpc-id,Values=$VPC_ID" \
    --query 'Subnets[].{Name:Tags[?Key==`Name`]|[0].Value,SubnetId:SubnetId,Cidr:CidrBlock,AZ:AvailabilityZone,PublicIpOnLaunch:MapPublicIpOnLaunch}' --output table
  section "Internet Gateway" ec2 describe-internet-gateways --filters "Name=attachment.vpc-id,Values=$VPC_ID" \
    --query 'InternetGateways[].{IgwId:InternetGatewayId,AttachedVpc:Attachments[0].VpcId,State:Attachments[0].State}' --output table
  section "Route tables (routes and subnet associations)" ec2 describe-route-tables --filters "Name=vpc-id,Values=$VPC_ID" "Name=tag:Project,Values=${PROJECT}" \
    --query 'RouteTables[].{Name:Tags[?Key==`Name`]|[0].Value,Subnets:join(`, `,Associations[].SubnetId),Routes:join(`; `,Routes[].join(` -> `,[DestinationCidrBlock,GatewayId]))}' --output table
  section "Security group inbound rules" ec2 describe-security-groups --filters "Name=group-name,Values=${SG_NAME}" "Name=vpc-id,Values=$VPC_ID" \
    --query 'SecurityGroups[0].IpPermissions[].{Port:FromPort,Protocol:IpProtocol,Source:IpRanges[0].CidrIp,Description:IpRanges[0].Description}' --output table
} > "$OUT"
echo "Evidence written to docs/evidence/aws-network.md"
