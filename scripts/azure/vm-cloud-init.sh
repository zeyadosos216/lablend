#!/bin/bash
# Azure VM first-boot bootstrap for LabLend (Ubuntu 24.04), passed as custom data.
# Installs Docker + Compose + Buildx, then waits for the separate managed data disk
# (LUN 0), formats it only if it is empty, and mounts it at /data.
# Log: /var/log/lablend-bootstrap.log
set -euxo pipefail
exec > >(tee -a /var/log/lablend-bootstrap.log) 2>&1

# --- Docker ------------------------------------------------------------------------
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q docker.io docker-compose-v2 docker-buildx git
systemctl enable --now docker
usermod -aG docker azureuser
docker compose version && docker buildx version

# --- Managed data disk (LUN 0) -> /data ------------------------------------------------
# Azure's udev rules name data disks by LUN, so the temporary resource disk is never picked.
for i in $(seq 1 60); do
  for p in /dev/disk/azure/data/by-lun/0 /dev/disk/azure/scsi1/lun0; do
    [ -e "$p" ] && DEV=$(readlink -f "$p") && break 2
  done
  sleep 5
done
[ -n "${DEV:-}" ] || { echo "No data disk at LUN 0"; exit 1; }
if ! blkid "$DEV"; then
  mkfs.ext4 -q -L lablend-data "$DEV"      # only when the disk is brand new
fi
mkdir -p /data
UUID=$(blkid -s UUID -o value "$DEV")
grep -q "$UUID" /etc/fstab || echo "UUID=$UUID /data ext4 defaults,nofail 0 2" >> /etc/fstab
mount -a
mkdir -p /data/postgres /data/uploads /data/caddy
chown 10001:10001 /data/uploads            # the app container's non-root user
df -h /data
echo "LABLEND_BOOTSTRAP_DONE"
