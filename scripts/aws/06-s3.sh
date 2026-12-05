#!/usr/bin/env bash
# Phase 6 (R3): private, versioned S3 bucket for condition photos and usage reports,
# then switch the running app on EC2 from local storage to S3. Safe to re-run.
#
#  bucket  lablend-photos-<account id>
#    - Block Public Access: all four settings on (nothing in it can be made public)
#    - Object Ownership: bucket owner enforced (ACLs disabled)
#    - Versioning: enabled (every return keeps the earlier photos as versions)
#    - Default encryption: SSE-S3 (AES-256)
#    - Bucket policy: deny any request that is not over HTTPS
#    - Lifecycle: usage reports (reports/) expire after 30 days, database
#      backups (backups/) after 14 days; old photo versions are kept (they ARE
#      the condition history)
#  server  .env gets STORAGE_BACKEND=s3 and S3_BUCKET; the app container is recreated.
#          It authenticates with the instance role (LabRole) via IMDSv2 - no keys.
#
# Usage: bash scripts/aws/06-s3.sh
set -euo pipefail
source "$(dirname "$0")/config.sh"
cd "$(dirname "$0")/../.."
BUCKET=$(bucket_name)

log "Bucket $BUCKET"
if aws s3api head-bucket --bucket "$BUCKET" >/dev/null 2>&1; then
  ok "exists"
else
  awsq s3api create-bucket --bucket "$BUCKET" --object-ownership BucketOwnerEnforced >/dev/null
  awsq s3api wait bucket-exists --bucket "$BUCKET"
  ok "created"
fi

awsq s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
  BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true
ok "Block Public Access: all on"

awsq s3api put-bucket-versioning --bucket "$BUCKET" --versioning-configuration Status=Enabled
ok "versioning enabled"

awsq s3api put-bucket-encryption --bucket "$BUCKET" --server-side-encryption-configuration \
  '{"Rules":[{"ApplyServerSideEncryptionByDefault":{"SSEAlgorithm":"AES256"},"BucketKeyEnabled":true}]}'
ok "default encryption SSE-S3"

awsq s3api put-bucket-policy --bucket "$BUCKET" --policy "$(cat <<EOF
{"Version":"2012-10-17","Statement":[{"Sid":"DenyInsecureTransport","Effect":"Deny","Principal":"*","Action":"s3:*",
 "Resource":["arn:aws:s3:::$BUCKET","arn:aws:s3:::$BUCKET/*"],"Condition":{"Bool":{"aws:SecureTransport":"false"}}}]}
EOF
)"
ok "policy: HTTPS only"

awsq s3api put-bucket-lifecycle-configuration --bucket "$BUCKET" --lifecycle-configuration \
  '{"Rules":[{"ID":"expire-usage-reports","Status":"Enabled","Filter":{"Prefix":"reports/"},
    "Expiration":{"Days":30},"NoncurrentVersionExpiration":{"NoncurrentDays":1}},
   {"ID":"expire-db-backups","Status":"Enabled","Filter":{"Prefix":"backups/"},
    "Expiration":{"Days":14},"NoncurrentVersionExpiration":{"NoncurrentDays":1}},
   {"ID":"abort-incomplete-uploads","Status":"Enabled","Filter":{},"AbortIncompleteMultipartUpload":{"DaysAfterInitiation":1}}]}'  >/dev/null
ok "lifecycle: reports/ expire after 30 days, backups/ after 14 days"

awsq s3api put-bucket-tagging --bucket "$BUCKET" --tagging "TagSet=[{Key=Name,Value=$BUCKET},{Key=Project,Value=$PROJECT}]"
ok "tagged"

# ---- switch the app on EC2 --------------------------------------------------------------
INSTANCE_ID=$(awsq ec2 describe-instances --filters "$(tag_filter ${PROJECT}-host)" "Name=instance-state-name,Values=running" \
  --query 'Reservations[0].Instances[0].InstanceId' --output text)
if [[ "$INSTANCE_ID" == "None" ]]; then
  echo "    (no running ${PROJECT}-host: bucket ready; run 03-ec2.sh + 04-deploy.sh, then this script again)"; exit 0
fi

log "Instance metadata: hop limit 2 (containers can reach the instance role through IMDSv2)"
awsq ec2 modify-instance-metadata-options --instance-id "$INSTANCE_ID" \
  --http-tokens required --http-endpoint enabled --http-put-response-hop-limit 2 >/dev/null
ok "IMDSv2 required, hop limit 2"

IP=$(awsq ec2 describe-instances --instance-ids "$INSTANCE_ID" --query 'Reservations[0].Instances[0].PublicIpAddress' --output text)
KEY="${SSH_KEY:-$HOME/.ssh/labsuser.pem}"
SSH=(ssh -i "$KEY" -o StrictHostKeyChecking=accept-new -o ConnectTimeout=10 "ec2-user@$IP")

log "Switching the app to S3 storage"
"${SSH[@]}" "BUCKET=$BUCKET bash -s" <<'REMOTE'
set -euo pipefail
cd ~/lablend
sed -i "s#^STORAGE_BACKEND=.*#STORAGE_BACKEND=s3#; s#^S3_BUCKET=.*#S3_BUCKET=$BUCKET#" .env
grep -E '^(STORAGE_BACKEND|S3_BUCKET)=' .env | sed 's/^/    /'
scripts/server/dc up -d app 2>&1 | tail -1
for i in $(seq 1 40); do
  [ "$(docker inspect -f '{{.State.Health.Status}}' lablend-app-1)" = healthy ] && break; sleep 3; done
curl -fsS localhost/health; echo
REMOTE
ok "app now stores photos and reports in s3://$BUCKET"
