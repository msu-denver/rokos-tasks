#!/usr/bin/env bash
# File: provision.sh
# Description: Creates the hosting resources with the Azure CLI: the game
#     VM (hibernation on, HTTPS only, no SSH), the wake Function, and the
#     two least-privilege roles that let the Function start the VM and
#     the VM hibernate itself. Safe to rerun: existing resources are kept.
#     Live LLM mode is not part of this; see go-live.sh.
# Author(s): Tyler Black
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/settings.sh"

ssh_key="${TMPDIR:-/tmp}/rokos-vm-key"

say() { printf '\n== %s\n' "$*"; }

exists() { "$@" >/dev/null 2>&1; }

create_network() {
  say "resource group, firewall, public IP"
  az group create -n "$RG" -l "$LOCATION" -o none
  if ! exists az network nsg show -g "$RG" -n rokos-nsg; then
    az network nsg create -g "$RG" -n rokos-nsg -o none
    # HTTPS, plus HTTP for Let's Encrypt and the redirect. Nothing else:
    # no SSH (manage the VM with `az vm run-command`), no database.
    az network nsg rule create -g "$RG" --nsg-name rokos-nsg \
      -n allow-web --priority 100 --direction Inbound --access Allow \
      --protocol Tcp --destination-port-ranges 80 443 -o none
  fi
  if ! exists az network public-ip show -g "$RG" -n rokos-ip; then
    az network public-ip create -g "$RG" -n rokos-ip --sku Standard \
      --allocation-method Static --dns-name "$DNS_LABEL" -o none
  fi
}

create_vm() {
  say "VM $VM ($VM_SIZE, hibernation on)"
  if exists az vm show -g "$RG" -n "$VM"; then
    return
  fi
  # A throwaway key: az needs one, but port 22 is closed. It's deleted
  # once the VM exists.
  rm -f "$ssh_key" "$ssh_key.pub"
  ssh-keygen -q -t ed25519 -N '' -f "$ssh_key"
  local init
  init="$(mktemp)"
  sed -e "s#__BRANCH__#$BRANCH#g" -e "s#__REPO__#$REPO#g" \
    -e "s#__SITE_HOST__#$SITE_HOST#g" "$HERE/cloud-init.yaml" > "$init"
  az vm create -g "$RG" -n "$VM" -l "$LOCATION" \
    --image Ubuntu2404 --size "$VM_SIZE" \
    --enable-hibernation true \
    --os-disk-size-gb 32 --storage-sku StandardSSD_LRS \
    --admin-username rokos --ssh-key-values "$ssh_key.pub" \
    --nsg rokos-nsg --public-ip-address rokos-ip \
    --assign-identity '[system]' \
    --custom-data "$init" -o none
  rm -f "$init" "$ssh_key" "$ssh_key.pub"
}

wait_for_bootstrap() {
  say "waiting for the VM's first-boot setup (a few minutes)"
  local out
  out="$(az vm run-command invoke -g "$RG" -n "$VM" \
    --command-id RunShellScript --query 'value[0].message' -o tsv \
    --scripts 'cloud-init status --wait >/dev/null; cloud-init status;
      tail -3 /var/log/cloud-init-output.log')"
  echo "$out"
  if ! grep -q "^bootstrap done$" <<<"$out"; then
    echo "First-boot setup failed; see /var/log/cloud-init-output.log" >&2
    exit 1
  fi
}

ensure_role() {
  # Creates the role, or narrows an existing one to exactly these actions.
  local name="$1" actions="$2" id scope
  scope="/subscriptions/$SUBSCRIPTION/resourceGroups/$RG"
  id="$(az role definition list --name "$name" --scope "$scope" \
    --query '[0].name' -o tsv 2>/dev/null)"
  if [[ -n "$id" ]]; then
    az role definition update -o none --role-definition "{
      \"name\": \"$id\",
      \"roleName\": \"$name\",
      \"description\": \"Roko's Tasks hosting: $name\",
      \"permissions\": [{\"actions\": $actions}],
      \"assignableScopes\": [\"$scope\"]
    }"
    return
  fi
  az role definition create -o none --role-definition "{
    \"Name\": \"$name\",
    \"Description\": \"Roko's Tasks hosting: $name\",
    \"Actions\": $actions,
    \"AssignableScopes\": [\"$scope\"]
  }"
  # New role definitions take a moment to replicate.
  sleep 20
}

assign_role() {
  local principal="$1" role="$2" scope="$3"
  if [[ -z "$(az role assignment list --assignee "$principal" \
      --role "$role" --scope "$scope" --query '[0].id' -o tsv)" ]]; then
    az role assignment create --assignee-object-id "$principal" \
      --assignee-principal-type ServicePrincipal \
      --role "$role" --scope "$scope" -o none
  fi
}

grant_vm_sleep() {
  say "VM may hibernate itself (nothing else)"
  ensure_role "$ROLE_SLEEPER" '[
    "Microsoft.Compute/virtualMachines/deallocate/action"]'
  local principal
  principal="$(az vm show -g "$RG" -n "$VM" --query identity.principalId -o tsv)"
  assign_role "$principal" "$ROLE_SLEEPER" "$(vm_id)"
}

create_function() {
  say "wake Function $FUNC_APP (Flex Consumption)"
  if ! exists az storage account show -g "$RG" -n "$STORAGE"; then
    az storage account create -g "$RG" -n "$STORAGE" -l "$LOCATION" \
      --sku Standard_LRS --kind StorageV2 --min-tls-version TLS1_2 \
      --allow-blob-public-access false -o none
  fi
  if ! exists az functionapp show -g "$RG" -n "$FUNC_APP"; then
    az functionapp create -g "$RG" -n "$FUNC_APP" \
      --storage-account "$STORAGE" --flexconsumption-location "$LOCATION" \
      --runtime python --runtime-version 3.13 --instance-memory 512 \
      --disable-app-insights true -o none
  fi
  az functionapp identity assign -g "$RG" -n "$FUNC_APP" -o none
  az functionapp config appsettings set -g "$RG" -n "$FUNC_APP" -o none \
    --settings "VM_RESOURCE_ID=$(vm_id)" "SITE_URL=https://$SITE_HOST"
  az functionapp cors remove -g "$RG" -n "$FUNC_APP" \
    --allowed-origins '*' -o none 2>/dev/null || true
  az functionapp cors add -g "$RG" -n "$FUNC_APP" \
    --allowed-origins "$PAGES_ORIGIN" -o none 2>/dev/null || true
  ensure_role "$ROLE_WAKER" '[
    "Microsoft.Compute/virtualMachines/instanceView/read",
    "Microsoft.Compute/virtualMachines/start/action"]'
  local principal
  principal="$(az functionapp identity show -g "$RG" -n "$FUNC_APP" \
    --query principalId -o tsv)"
  assign_role "$principal" "$ROLE_WAKER" "$(vm_id)"
  deploy_function
}

deploy_function() {
  say "deploy the wake Function code"
  local zip
  zip="$(mktemp -d)/wake.zip"
  # Only the runtime files: never a local.settings.json or a cache.
  (cd "$HERE/wake_function" && zip -q "$zip" \
    function_app.py wake_logic.py host.json requirements.txt)
  az functionapp deployment source config-zip -g "$RG" -n "$FUNC_APP" \
    --src "$zip" --build-remote true -o none
  rm -f "$zip"
}

main() {
  create_network
  create_vm
  wait_for_bootstrap
  grant_vm_sleep
  create_function
  say "done"
  echo "Game:      https://$SITE_HOST"
  echo "Wake API:  https://$(function_host)/api/wake"
}

if [[ "${1:-}" == "--function-only" ]]; then
  deploy_function
else
  main
fi
