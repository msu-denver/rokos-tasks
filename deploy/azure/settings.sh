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
BRANCH="${BRANCH:-feature/deploy-azure-hosting}"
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

vm_id() {
  echo "/subscriptions/$SUBSCRIPTION/resourceGroups/$RG/providers/Microsoft.Compute/virtualMachines/$VM"
}
