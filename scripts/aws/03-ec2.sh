#!/usr/bin/env bash
# Phase 5 (R1 EC2, R3 IAM, R4 EBS): launch the LabLend Compose host and attach a
# separate EBS data volume. Safe to re-run: reuses the instance and volume if
# they exist (and starts the instance if it was stopped).
#
#   EC2 t3.small, Amazon Linux 2023 (latest AMI from SSM), public subnet,
#   security group lablend-web-sg, key pair vockey, LabInstanceProfile (LabRole),
#   IMDSv2 required, 8 GiB gp3 root, + 10 GiB gp3 data volume at /data.
set -euo pipefail
source "$(dirname "$0")/config.sh"

INSTANCE_TYPE="${INSTANCE_TYPE:-t3.small}"
KEY_NAME="${KEY_NAME:-vockey}"
PROFILE="${PROFILE:-LabInstanceProfile}"
DATA_GB="${DATA_GB:-10}"
USER_DATA="$(dirname "$0")/ec2-user-data.sh"

SUBNET_ID=$(awsq ec2 describe-subnets --filters "$(tag_filter ${PROJECT}-public-subnet)" --query 'Subnets[0].SubnetId' --output text)
SG_ID=$(awsq ec2 describe-security-groups --filters "Name=group-name,Values=$SG_NAME" --query 'SecurityGroups[0].GroupId' --output text)
[[ "$SUBNET_ID" != "None" && "$SG_ID" != "None" ]] || { echo "Network missing - run 01-network.sh first"; exit 1; }

# --- Instance ----------------------------------------------------------------------------
log "EC2 instance ${PROJECT}-host"
INSTANCE_ID=$(awsq ec2 describe-instances \
  --filters "$(tag_filter ${PROJECT}-host)" "Name=instance-state-name,Values=pending,running,stopping,stopped" \
  --query 'Reservations[0].Instances[0].InstanceId' --output text)
if [[ "$INSTANCE_ID" == "None" ]]; then
  AMI_ID=$(awsq ssm get-parameters --names /aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64 \
            --query 'Parameters[0].Value' --output text)
  ok "Amazon Linux 2023 AMI: $AMI_ID"
  INSTANCE_ID=$(awsq ec2 run-instances --image-id "$AMI_ID" --instance-type "$INSTANCE_TYPE" \
    --key-name "$KEY_NAME" --subnet-id "$SUBNET_ID" --security-group-ids "$SG_ID" \
    --iam-instance-profile "Name=$PROFILE" \
    --metadata-options "HttpTokens=required,HttpEndpoint=enabled,HttpPutResponseHopLimit=2" \
    --block-device-mappings '[{"DeviceName":"/dev/xvda","Ebs":{"VolumeSize":8,"VolumeType":"gp3","DeleteOnTermination":true}}]' \
    --user-data "file://$USER_DATA" \
    --tag-specifications "$(tags instance ${PROJECT}-host)" "$(tags volume ${PROJECT}-root)" \
    --query 'Instances[0].InstanceId' --output text)
  ok "launched $INSTANCE_ID ($INSTANCE_TYPE)"
else
  STATE=$(awsq ec2 describe-instances --instance-ids "$INSTANCE_ID" --query 'Reservations[0].Instances[0].State.Name' --output text)
  ok "exists $INSTANCE_ID ($STATE)"
  if [[ "$STATE" == "stopping" ]]; then awsq ec2 wait instance-stopped --instance-ids "$INSTANCE_ID"; STATE=stopped; fi
  if [[ "$STATE" == "stopped" ]]; then awsq ec2 start-instances --instance-ids "$INSTANCE_ID" >/dev/null; ok "starting"; fi
fi
awsq ec2 wait instance-running --instance-ids "$INSTANCE_ID"
ok "running"

# --- EBS data volume (separate from the instance lifecycle) ----------------------------------
log "EBS data volume ${PROJECT}-data (${DATA_GB} GiB gp3)"
VOLUME_ID=$(awsq ec2 describe-volumes --filters "$(tag_filter ${PROJECT}-data)" --query 'Volumes[0].VolumeId' --output text)
if [[ "$VOLUME_ID" == "None" ]]; then
  VOLUME_ID=$(awsq ec2 create-volume --availability-zone "$AZ" --size "$DATA_GB" --volume-type gp3 \
               --tag-specifications "$(tags volume ${PROJECT}-data)" --query 'VolumeId' --output text)
  awsq ec2 wait volume-available --volume-ids "$VOLUME_ID"
  ok "created $VOLUME_ID"
else ok "exists $VOLUME_ID"; fi
ATTACHED_TO=$(awsq ec2 describe-volumes --volume-ids "$VOLUME_ID" --query 'Volumes[0].Attachments[0].InstanceId' --output text)
if [[ "$ATTACHED_TO" != "$INSTANCE_ID" ]]; then
  awsq ec2 attach-volume --volume-id "$VOLUME_ID" --instance-id "$INSTANCE_ID" --device /dev/sdf >/dev/null
  awsq ec2 wait volume-in-use --volume-ids "$VOLUME_ID"
  ok "attached to $INSTANCE_ID as /dev/sdf"
else ok "attached to $INSTANCE_ID"; fi

PUBLIC_IP=$(awsq ec2 describe-instances --instance-ids "$INSTANCE_ID" --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)
log "Done"
cat <<EOF
    INSTANCE_ID=$INSTANCE_ID
    VOLUME_ID=$VOLUME_ID
    PUBLIC_IP=$PUBLIC_IP
    ssh -i ~/.ssh/labsuser.pem ec2-user@$PUBLIC_IP
EOF
