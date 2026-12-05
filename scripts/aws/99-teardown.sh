#!/usr/bin/env bash
# Cleanup (R8): removes every AWS resource LabLend created, in dependency order.
# Resources are found by the tag Project=lablend (and the bucket by its name),
# so nothing else in the account is touched.
#
#   bash scripts/aws/99-teardown.sh              DRY RUN (default): list what would be deleted
#   bash scripts/aws/99-teardown.sh --yes        delete everything
#   bash scripts/aws/99-teardown.sh --yes --keep-data
#                                                delete compute + network, keep the EBS data
#                                                volume, its snapshots and the S3 bucket
#
# Order: EC2 instance -> Elastic IP -> data volume + snapshots -> S3 bucket (all
# versions) -> security group -> subnets -> route tables -> internet gateway -> VPC.
# Every step checks that the resource still exists, so the script can be re-run after
# an interruption. Exit code is non-zero if anything is left over.
#
# Not deleted (not ours): the Learner Lab key pair "vockey", LabRole/LabInstanceProfile.
# Outside AWS: release the DuckDNS name on duckdns.org if it is no longer needed.
set -euo pipefail
source "$(dirname "$0")/config.sh"

APPLY=false; KEEP_DATA=false
for a in "$@"; do
  case "$a" in
    --yes) APPLY=true ;;
    --keep-data) KEEP_DATA=true ;;
    *) echo "unknown option $a (use --yes, --keep-data)"; exit 2 ;;
  esac
done
PF="Name=tag:Project,Values=$PROJECT"
BUCKET=$(bucket_name)
$APPLY && MODE="DELETING" || MODE="DRY RUN - nothing is deleted (add --yes)"
log "LabLend teardown: $MODE$($KEEP_DATA && echo ', keeping data')"

ids() { awsq "$@" --output text | tr '\t' '\n' | grep -v '^None$' | grep -v '^$' || true; }
FAILED=0
act() {  # description, command...   (retries: AWS releases dependencies with a delay)
  local what="$1"; shift
  if ! $APPLY; then echo "    would delete $what"; return 0; fi
  local i err=""
  for i in $(seq 1 12); do
    if err=$("$@" 2>&1 >/dev/null); then ok "deleted $what"; return 0; fi
    python -c "import time; time.sleep(10)"
  done
  echo "    FAILED to delete $what: $(echo "$err" | tr -d '\r' | tail -1)"; FAILED=1
}
keep() { echo "    keep $1 (--keep-data)"; }

# 1. EC2 instance(s)
INSTANCES=$(ids ec2 describe-instances --filters "$PF" "Name=instance-state-name,Values=pending,running,stopping,stopped" --query 'Reservations[].Instances[].InstanceId')
for i in $INSTANCES; do act "instance $i" aws ec2 terminate-instances --instance-ids "$i"; done
if $APPLY && [[ -n "$INSTANCES" ]]; then awsq ec2 wait instance-terminated --instance-ids $INSTANCES; ok "instances terminated"; fi

# 2. Elastic IP(s) - idle addresses are charged
for a in $(ids ec2 describe-addresses --filters "$PF" --query 'Addresses[].AllocationId'); do
  assoc=$(awsq ec2 describe-addresses --allocation-ids "$a" --query 'Addresses[0].AssociationId' --output text)
  if $APPLY && [[ "$assoc" != "None" ]]; then awsq ec2 disassociate-address --association-id "$assoc"; fi
  act "Elastic IP $a" aws ec2 release-address --allocation-id "$a"
done

# 3. EBS data volume(s) and snapshots (the root volume is deleted with the instance)
# (volumes with DeleteOnTermination=true, i.e. the root disk, go away with the instance)
for v in $(ids ec2 describe-volumes --filters "$PF" --query 'Volumes[?!(Attachments[0].DeleteOnTermination)].VolumeId'); do
  if $KEEP_DATA; then keep "volume $v"; else
    $APPLY && awsq ec2 wait volume-available --volume-ids "$v" 2>/dev/null || true
    act "volume $v" aws ec2 delete-volume --volume-id "$v"
  fi
done
for s in $(ids ec2 describe-snapshots --owner-ids self --filters "$PF" --query 'Snapshots[].SnapshotId'); do
  if $KEEP_DATA; then keep "snapshot $s"; else act "snapshot $s" aws ec2 delete-snapshot --snapshot-id "$s"; fi
done

# 4. S3 bucket: a versioned bucket must be emptied of every version and delete marker first
if aws s3api head-bucket --bucket "$BUCKET" >/dev/null 2>&1; then
  if $KEEP_DATA; then keep "bucket s3://$BUCKET"
  else
    # Every object version + delete marker, as the delete-objects payload (max 1000 per call).
    versions_payload() {
      awsq s3api list-object-versions --bucket "$BUCKET" --max-items 1000 --output json | python -c "
import json, sys
raw = sys.stdin.read()
d = json.loads(raw) if raw.strip() else {}
objs = [{'Key': v['Key'], 'VersionId': v['VersionId']} for v in (d.get('Versions') or []) + (d.get('DeleteMarkers') or [])]
print(json.dumps({'Objects': objs, 'Quiet': True}))"
    }
    count() { python -c "import json,sys; print(len(json.load(sys.stdin)['Objects']))"; }
    n=$(versions_payload | count)
    if $APPLY; then
      while :; do
        batch=$(versions_payload)
        [[ "$(count <<<"$batch")" == 0 ]] && break
        awsq s3api delete-objects --bucket "$BUCKET" --delete "$batch" >/dev/null
      done
      ok "emptied s3://$BUCKET ($n object versions)"
    fi
    act "bucket s3://$BUCKET ($n object versions)" aws s3api delete-bucket --bucket "$BUCKET"
  fi
fi

# 5. Network (only after the instance is gone: its network interface uses the subnet and SG)
VPC=$(awsq ec2 describe-vpcs --filters "$PF" --query 'Vpcs[0].VpcId' --output text)
if [[ "$VPC" != "None" ]]; then
  for g in $(ids ec2 describe-security-groups --filters "Name=vpc-id,Values=$VPC" "$PF" --query 'SecurityGroups[].GroupId'); do
    act "security group $g" aws ec2 delete-security-group --group-id "$g"; done
  for s in $(ids ec2 describe-subnets --filters "Name=vpc-id,Values=$VPC" --query 'Subnets[].SubnetId'); do
    act "subnet $s" aws ec2 delete-subnet --subnet-id "$s"; done
  for r in $(ids ec2 describe-route-tables --filters "Name=vpc-id,Values=$VPC" "$PF" --query 'RouteTables[].RouteTableId'); do
    act "route table $r" aws ec2 delete-route-table --route-table-id "$r"; done
  for g in $(ids ec2 describe-internet-gateways --filters "Name=attachment.vpc-id,Values=$VPC" --query 'InternetGateways[].InternetGatewayId'); do
    $APPLY && awsq ec2 detach-internet-gateway --internet-gateway-id "$g" --vpc-id "$VPC"
    act "internet gateway $g" aws ec2 delete-internet-gateway --internet-gateway-id "$g"; done
  act "VPC $VPC" aws ec2 delete-vpc --vpc-id "$VPC"
fi

# 6. Verify: what is still tagged Project=lablend?
if $APPLY; then
  log "Left over"
  LEFT=$(awsq resourcegroupstaggingapi get-resources --tag-filters "Key=Project,Values=$PROJECT" --query 'ResourceTagMappingList[].ResourceARN' --output text 2>/dev/null | tr '\t' '\n' | grep -v '^$' || true)
  if [[ -z "$LEFT" ]]; then ok "nothing tagged Project=$PROJECT remains"
  else echo "$LEFT" | sed 's/^/    /'; echo "    (the tag index lags a few minutes; terminated instances stay listed for about an hour)"; fi
fi
[[ "$FAILED" == 0 ]] || { echo "    some deletions failed - re-run to retry"; exit 1; }
echo
echo "    Also: release the DuckDNS name on duckdns.org if it is no longer needed."
