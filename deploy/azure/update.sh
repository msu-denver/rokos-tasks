#!/usr/bin/env bash
# File: update.sh
# Description: Deploys the latest commit of BRANCH to the game VM: wakes
#     it if it's asleep, pulls the branch, and reruns bootstrap.sh, which
#     keeps the VM's settings, rebuilds the images, and restarts what
#     changed. Also redeploys the wake Function's code.
# Author(s): Tyler Black
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/settings.sh"

az vm start -g "$RG" -n "$VM" -o none
az vm run-command invoke -g "$RG" -n "$VM" --command-id RunShellScript \
  --query 'value[0].message' -o tsv --scripts "
set -e
cd /opt/rokos
git fetch -q origin '$BRANCH'
git checkout -q -B '$BRANCH' 'origin/$BRANCH'
git log --oneline -1
bash deploy/azure/vm/bootstrap.sh '$SITE_HOST' 2>&1 | tail -20
"
"$HERE/provision.sh" --function-only
