#!/usr/bin/env bash
# File: settings.sh
# Description: Names shared by the hosting scripts (provision, update,
#     go-live, stop-live). Sourced, never run. Holds no secrets.
# Author(s): Tyler Black

LOCATION=northcentralus
RG=rokos-hosting-rg
VM=rokos-vm
# 2 vCPU (the runner's cpus: 2 needs both), 4 GB, supports hibernation.
VM_SIZE=Standard_B2als_v2
DNS_LABEL=rokos-tasks
SITE_HOST="$DNS_LABEL.$LOCATION.cloudapp.azure.com"
REPO=https://github.com/msu-denver/rokos-tasks.git
# The branch the VM runs. dev until the release, then BRANCH=main.
BRANCH="${BRANCH:-dev}"
PAGES_ORIGIN=https://msu-denver.github.io
SUBSCRIPTION="$(az account show --query id -o tsv)"
# Globally unique names, stable per subscription.
SUFFIX="${SUBSCRIPTION:0:6}"
FUNC_APP="rokos-wake-$SUFFIX"
STORAGE="rokoswake$SUFFIX"
ROLE_WAKER="Rokos Tasks VM Waker $SUFFIX"
ROLE_SLEEPER="Rokos Tasks VM Sleeper $SUFFIX"
OPENAI_RG=rokos-tasks-rg
OPENAI_ACCOUNT=rokos-tasks-openai-533e46

function_host() {
  az functionapp show -g "$RG" -n "$FUNC_APP" \
    --query properties.defaultHostName -o tsv
}

# Refuse to deploy local files that differ from the pushed branch, and set
# DEPLOY_SHA to the commit checked, so the VM, the wake Function, and the
# loading page all ship that one commit.
require_pushed() {
  local root
  root="$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse --show-toplevel)"
  git -C "$root" fetch -q origin "$BRANCH"
  DEPLOY_SHA="$(git -C "$root" rev-parse "origin/$BRANCH")"
  if ! git -C "$root" diff --quiet "$DEPLOY_SHA" -- "$@"; then
    echo "Local $* differ from origin/$BRANCH. Push or check out" >&2
    echo "$BRANCH first, so everything deploys from the same commit." >&2
    exit 1
  fi
}

vm_id() {
  echo "/subscriptions/$SUBSCRIPTION/resourceGroups/$RG/providers/Microsoft.Compute/virtualMachines/$VM"
}
