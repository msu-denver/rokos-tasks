#!/usr/bin/env bash
# File: stop-live.sh
# Description: Kill switch: turns live LLM mode off on the game VM and
#     removes the VM identity's access to Azure OpenAI. Anyone may run it.
# Author(s): Tyler Black
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/settings.sh"

principal="$(az vm show -g "$RG" -n "$VM" --query identity.principalId -o tsv)"
openai_id="$(az cognitiveservices account show -g "$OPENAI_RG" \
  -n "$OPENAI_ACCOUNT" --query id -o tsv)"
# Every role this identity holds on the OpenAI account goes, including
# the built-in OpenAI User role an older go-live.sh granted.
ids="$(az role assignment list --assignee "$principal" --scope "$openai_id" \
  --query '[].id' -o tsv)"
if [[ -n "$ids" ]]; then
  # shellcheck disable=SC2086  # one argument per assignment id
  az role assignment delete --ids $ids -o none
fi
left="$(az role assignment list --assignee "$principal" --scope "$openai_id" \
  --query 'length(@)' -o tsv)"
[[ "$left" == "0" ]] || {
  echo "The VM still holds $left OpenAI role assignment(s)." >&2
  exit 1
}

az vm start -g "$RG" -n "$VM" -o none
# run-command reports success whatever the script does: require a marker.
out="$(az vm run-command invoke -g "$RG" -n "$VM" --command-id RunShellScript \
  --query 'value[0].message' -o tsv --scripts "
set -e
sed -i -e 's#^LLM_MODE=.*#LLM_MODE=fake#' -e 's#^CONFIRM_LIVE=.*#CONFIRM_LIVE=#' \
  -e 's#^AZURE_OPENAI_AUTH=.*#AZURE_OPENAI_AUTH=#' /etc/rokos/prod.env
/opt/rokos/deploy/azure/vm/compose.sh up -d refill
grep -E '^LLM_MODE=' /etc/rokos/prod.env
echo ROKOS-LIVE-OFF-9b47
")"
echo "$out"
grep -qx "ROKOS-LIVE-OFF-9b47" <<<"$out" || {
  echo "Access is removed, but turning live mode off on the VM failed." >&2
  exit 1
}
echo "Live mode is off and the VM has no OpenAI access."
