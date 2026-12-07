#!/usr/bin/env bash
# File: stop-live.sh
# Description: Kill switch: turns live LLM mode off on the game VM and
#     removes the VM identity's access to Azure OpenAI. Anyone may run it.
# Author(s): Tyler Black
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/settings.sh"

# Two independent steps; a failure in one never skips the other.
#   1. The VM: refill back to fake mode (stops spending right away).
#   2. Azure: every OpenAI role the VM's identity holds is removed.
failed=0

turn_off_on_vm() {
  az vm start -g "$RG" -n "$VM" -o none || return 1
  # run-command reports success whatever the script does: require a
  # marker the script prints only after every check passed.
  local out
  out="$(az vm run-command invoke -g "$RG" -n "$VM" \
    --command-id RunShellScript --query 'value[0].message' -o tsv --scripts "
set -e
sed -i -e 's#^LLM_MODE=.*#LLM_MODE=fake#' -e 's#^CONFIRM_LIVE=.*#CONFIRM_LIVE=#' \
  -e 's#^AZURE_OPENAI_AUTH=.*#AZURE_OPENAI_AUTH=#' /etc/rokos/prod.env
grep -qx 'LLM_MODE=fake' /etc/rokos/prod.env
grep -qx 'CONFIRM_LIVE=' /etc/rokos/prod.env
/opt/rokos/deploy/azure/vm/compose.sh up -d refill
/opt/rokos/deploy/azure/vm/compose.sh exec -T refill printenv LLM_MODE \
  | grep -qx fake
echo ROKOS-LIVE-OFF-9b47
")" || return 1
  echo "$out"
  grep -qx "ROKOS-LIVE-OFF-9b47" <<<"$out"
}

remove_access() {
  local principal openai_id ids left
  principal="$(az vm show -g "$RG" -n "$VM" \
    --query identity.principalId -o tsv)" || return 1
  openai_id="$(az cognitiveservices account show -g "$OPENAI_RG" \
    -n "$OPENAI_ACCOUNT" --query id -o tsv)" || return 1
  # Every role this identity holds on the OpenAI account goes, including
  # the built-in OpenAI User role an older go-live.sh granted.
  ids="$(az role assignment list --assignee "$principal" \
    --scope "$openai_id" --query '[].id' -o tsv)" || return 1
  if [[ -n "$ids" ]]; then
    # shellcheck disable=SC2086  # one argument per assignment id
    az role assignment delete --ids $ids -o none || return 1
  fi
  # Inherited grants (resource group, subscription) count too.
  left="$(az role assignment list --assignee "$principal" \
    --scope "$openai_id" --include-inherited \
    --query 'length(@)' -o tsv)" || return 1
  if [[ "$left" != "0" ]]; then
    echo "The VM still holds $left role assignment(s) that reach the" >&2
    echo "OpenAI account. Remove them in the portal." >&2
    return 1
  fi
}

if turn_off_on_vm; then
  echo "VM: live mode is off."
else
  echo "VM: turning live mode off FAILED." >&2
  failed=1
fi
if remove_access; then
  echo "Azure: the VM holds no OpenAI role. Azure can take a few minutes"
  echo "to stop honoring tokens it already issued."
else
  echo "Azure: removing the VM's OpenAI access FAILED." >&2
  failed=1
fi
exit "$failed"
