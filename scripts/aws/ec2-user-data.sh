#!/bin/bash
# EC2 first-boot bootstrap for LabLend (Amazon Linux 2023), passed as user data.
# Installs Docker + Compose + Buildx, then waits for the separate EBS data
# volume, formats it only if it is empty, and mounts it at /data.
# Log: /var/log/lablend-bootstrap.log
set -euxo pipefail
exec > >(tee -a /var/log/lablend-bootstrap.log) 2>&1

# --- Docker ------------------------------------------------------------------------
dnf install -y docker git
systemctl enable --now docker
usermod -aG docker ec2-user
mkdir -p /usr/local/lib/docker/cli-plugins
latest() { curl -fsSLI -o /dev/null -w '%{url_effective}' "https://github.com/docker/$1/releases/latest" | sed 's#.*/##'; }
COMPOSE_VER=$(latest compose); BUILDX_VER=$(latest buildx)
curl -fsSL "https://github.com/docker/compose/releases/download/${COMPOSE_VER}/docker-compose-linux-x86_64" \
  -o /usr/local/lib/docker/cli-plugins/docker-compose
curl -fsSL "https://github.com/docker/buildx/releases/download/${BUILDX_VER}/buildx-${BUILDX_VER}.linux-amd64" \
  -o /usr/local/lib/docker/cli-plugins/docker-buildx
chmod +x /usr/local/lib/docker/cli-plugins/*
docker compose version && docker buildx version

# --- EBS data volume -> /data ---------------------------------------------------------
# The volume is attached as /dev/sdf, which Nitro instances expose as an NVMe disk.
# Find the disk that is not the root disk (it may appear a little after boot).
ROOT_DISK=$(lsblk -no PKNAME "$(findmnt -no SOURCE /)")
for i in $(seq 1 60); do
  DATA_DISK=$(lsblk -dno NAME,TYPE | awk -v r="$ROOT_DISK" '$2=="disk" && $1!=r {print $1; exit}')
  [ -n "$DATA_DISK" ] && break
  sleep 5
done
[ -n "$DATA_DISK" ] || { echo "No data volume attached"; exit 1; }
DEV="/dev/$DATA_DISK"
if ! blkid "$DEV"; then
  mkfs.xfs -L lablend-data "$DEV"          # only when the volume is brand new
fi
mkdir -p /data
UUID=$(blkid -s UUID -o value "$DEV")
grep -q "$UUID" /etc/fstab || echo "UUID=$UUID /data xfs defaults,nofail 0 2" >> /etc/fstab
mount -a
mkdir -p /data/postgres /data/uploads
chown 10001:10001 /data/uploads            # the app container's non-root user
df -h /data
echo "LABLEND_BOOTSTRAP_DONE"
