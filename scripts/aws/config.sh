#!/usr/bin/env bash
# Shared settings for the LabLend AWS CLI scripts (sourced by every script).
# Works in Git Bash on Windows, macOS/Linux terminals and AWS CloudShell.

export AWS_REGION="${AWS_REGION:-us-east-1}"
export AWS_DEFAULT_REGION="$AWS_REGION"
export AWS_PAGER=""              # never open a pager
export MSYS_NO_PATHCONV=1        # Git Bash: don't rewrite arguments that look like paths

# Windows: find the AWS CLI even if this terminal was opened before it was installed.
if ! command -v aws >/dev/null 2>&1 && [[ -x "/c/Program Files/Amazon/AWSCLIV2/aws.exe" ]]; then
  export PATH="/c/Program Files/Amazon/AWSCLIV2:$PATH"
fi
command -v aws >/dev/null 2>&1 || { echo "AWS CLI not found - install AWS CLI v2 first"; exit 1; }

PROJECT="${LABLEND_PROJECT:-lablend}"   # override only for throw-away test stacks (98-teardown-test.sh)
AZ="${AWS_REGION}a"
VPC_CIDR="10.0.0.0/16"
PUBLIC_CIDR="10.0.1.0/24"
PRIVATE_CIDR="10.0.2.0/24"
SG_NAME="${PROJECT}-web-sg"
# S3 bucket names are global, so the account id makes ours unique.
bucket_name() { echo "${PROJECT}-photos-$(awsq sts get-caller-identity --query Account --output text)"; }

# AWS CLI on Windows prints CRLF line endings; strip them so values compare cleanly.
awsq() { aws "$@" | tr -d '\r'; }

# Look up a resource id by its Name tag ("None" when it does not exist yet).
tag_filter() { echo "Name=tag:Name,Values=$1"; }
tags() { echo "ResourceType=$1,Tags=[{Key=Name,Value=$2},{Key=Project,Value=${PROJECT}}]"; }

log() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
ok()  { printf '    \033[32m✓\033[0m %s\n' "$*"; }

# Windows curl.exe cannot write to /dev/null (MSYS_NO_PATHCONV keeps the path as is).
NULLDEV=/dev/null; [[ "${OSTYPE:-}" == msys* || "${OSTYPE:-}" == cygwin* ]] && NULLDEV=NUL
