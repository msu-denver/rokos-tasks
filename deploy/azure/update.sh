#!/usr/bin/env bash
# File: update.sh
# Description: Deploys the latest pushed commit of BRANCH (the same one
#     for the VM and the wake Function) to the game VM: wakes
#     it if it's asleep, pulls the branch, and reruns bootstrap.sh, which
#     keeps the VM's settings, rebuilds the images, and restarts what
#     changed. Also redeploys the wake Function's code.
# Author(s): Tyler Black
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/settings.sh"

require_pushed deploy/azure/wake_function
az vm start -g "$RG" -n "$VM" -o none
# run-command reports success whatever the script does, so the script
# prints a marker only when bootstrap.sh succeeded, and this checks it.
out="$(az vm run-command invoke -g "$RG" -n "$VM" \
  --command-id RunShellScript --query 'value[0].message' -o tsv --scripts "
set -e
cd /opt/rokos
git fetch -q origin '$BRANCH'
git checkout -q -B '$BRANCH' '$DEPLOY_SHA'
git log --oneline -1
bash deploy/azure/vm/bootstrap.sh '$SITE_HOST' > /var/log/rokos-update.log 2>&1 \
  || { tail -30 /var/log/rokos-update.log; exit 1; }
tail -5 /var/log/rokos-update.log
echo ROKOS-UPDATE-OK-7f3c
")"
echo "$out"
grep -qx "ROKOS-UPDATE-OK-7f3c" <<<"$out" || { echo "Update failed." >&2; exit 1; }
"$HERE/provision.sh" --function-only
