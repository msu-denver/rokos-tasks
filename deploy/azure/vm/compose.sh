#!/usr/bin/env bash
# File: compose.sh
# Description: Docker Compose with the production files and the VM's
#     root-only settings file. Every production compose command goes
#     through this, so none can miss the override or read a repo .env.
# Author(s): Tyler Black
set -euo pipefail
cd /opt/rokos
exec docker compose \
  --project-name rokos \
  --env-file /etc/rokos/prod.env \
  -f docker-compose.yml \
  -f deploy/azure/compose.prod.yml \
  "$@"
