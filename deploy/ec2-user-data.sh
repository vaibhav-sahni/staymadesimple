#!/bin/bash
# EC2 user-data / setup script for Ubuntu 22.04/24.04 (t3.micro).
# Paste into "Advanced details > User data" at launch, or run with sudo on a fresh box.
# Installs Docker + compose plugin, fetches the repo, generates .env with random
# secrets (only if absent) and starts the stack on port 80. Idempotent.
set -euxo pipefail
exec > >(tee -a /var/log/xooms-setup.log) 2>&1

REPO_URL="${REPO_URL:-https://github.com/vaibhav-sahni/staymadesimple.git}"
APP_DIR="${APP_DIR:-/opt/xooms}"
export DEBIAN_FRONTEND=noninteractive

# --- Docker Engine + compose plugin (official apt repo) ---
if ! command -v docker >/dev/null; then
  apt-get update
  apt-get install -y ca-certificates curl git openssl
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "$VERSION_CODENAME") stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update
  apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
fi
systemctl enable --now docker
usermod -aG docker ubuntu 2>/dev/null || true

# --- 1 GB RAM box: add 2 GB swap so Postgres + API don't get OOM-killed ---
if ! swapon --show | grep -q /swapfile; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

# --- App files (compose file, DB init script, SQL schema/seed) ---
if [ -d "$APP_DIR/.git" ]; then
  git -C "$APP_DIR" pull --ff-only
else
  git clone "$REPO_URL" "$APP_DIR"
fi
cd "$APP_DIR"

# --- Secrets: generated on the server, never stored in the repo ---
if [ ! -f .env ]; then
  umask 077
  cat > .env <<ENV
DB_PASSWORD=$(openssl rand -hex 24)
SECRET_KEY=$(openssl rand -hex 32)
IMAGE_TAG=0.1.0
ENV
fi

docker compose -f compose.prod.yaml pull
docker compose -f compose.prod.yaml up -d
