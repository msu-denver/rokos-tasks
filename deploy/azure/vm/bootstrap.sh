#!/usr/bin/env bash
# File: bootstrap.sh
# Description: One-time setup of the game VM, run by cloud-init as root
#     after it clones the repo to /opt/rokos. Installs Docker, writes the
#     root-only settings file with secrets generated here (they never leave
#     the VM), installs the systemd units, and starts the stack. Safe to
#     run again: it keeps an existing settings file.
# Author(s): Tyler Black
set -euo pipefail

SITE_HOST="${1:?usage: bootstrap.sh <site host>}"
ROOT=/opt/rokos
SETTINGS=/etc/rokos/prod.env

install_docker() {
  if command -v docker >/dev/null && docker compose version >/dev/null; then
    return
  fi
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/ubuntu/gpg \
    -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  . /etc/os-release
  echo "deb [arch=$(dpkg --print-architecture)" \
    "signed-by=/etc/apt/keyrings/docker.asc]" \
    "https://download.docker.com/linux/ubuntu ${VERSION_CODENAME} stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -q
  apt-get install -y -q docker-ce docker-ce-cli containerd.io \
    docker-buildx-plugin docker-compose-plugin
  # Bounded container logs, so a chatty container can't fill the disk.
  echo '{"log-driver": "local"}' > /etc/docker/daemon.json
  systemctl restart docker
}

write_settings() {
  if [[ -f "$SETTINGS" ]]; then
    return
  fi
  local db_password
  db_password="$(openssl rand -hex 32)"
  install -d -m 0700 /etc/rokos
  umask 077
  cat > "$SETTINGS" <<EOF
# Production settings. Root-only; never copy this file off the VM.
SITE_HOST=${SITE_HOST}
SECRET_KEY=$(openssl rand -hex 48)
POSTGRES_USER=rokos
POSTGRES_PASSWORD=${db_password}
POSTGRES_DB=rokos_tasks
DATABASE_URL=postgresql+psycopg://rokos:${db_password}@db:5432/rokos_tasks
# Spend caps (USD). The admin page can change the caps up to the ceiling.
LLM_TOTAL_BUDGET_USD=50
LLM_DAILY_BUDGET_USD=3
LLM_BUDGET_CEILING_USD=60
# Live mode is off until a human runs deploy/azure/go-live.sh.
LLM_MODE=fake
CONFIRM_LIVE=
AZURE_OPENAI_ENDPOINT=
AZURE_OPENAI_AUTH=
EOF
  umask 022
  printf 'SITE_HOST=%s\nIDLE_MINUTES=60\n' "$SITE_HOST" > /etc/rokos/idle.env
}

install_units() {
  install -d -m 0755 /var/log/rokos-caddy /var/lib/rokos
  for unit in rokos.service rokos-idle.service rokos-idle.timer; do
    install -m 0644 "$ROOT/deploy/azure/vm/$unit" "/etc/systemd/system/$unit"
  done
  systemctl daemon-reload
  systemctl enable rokos.service rokos-idle.timer
}

install_docker
write_settings
install_units
"$ROOT/deploy/azure/vm/compose.sh" build
"$ROOT/deploy/azure/vm/compose.sh" up -d --remove-orphans
systemctl start rokos-idle.timer
echo "bootstrap done"
