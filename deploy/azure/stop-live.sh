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
for role in "Rokos Tasks OpenAI Chat $SUFFIX" "Cognitive Services OpenAI User"; do
  az role assignment delete --assignee "$principal" --scope "$openai_id" \
    --role "$role" 2>/dev/null || true
done

az vm start -g "$RG" -n "$VM" -o none
az vm run-command invoke -g "$RG" -n "$VM" --command-id RunShellScript \
  --query 'value[0].message' -o tsv --scripts "
set -e
sed -i -e 's#^LLM_MODE=.*#LLM_MODE=fake#' -e 's#^CONFIRM_LIVE=.*#CONFIRM_LIVE=#' \
  -e 's#^AZURE_OPENAI_AUTH=.*#AZURE_OPENAI_AUTH=#' /etc/rokos/prod.env
/opt/rokos/deploy/azure/vm/compose.sh up -d refill
grep -E '^LLM_MODE=' /etc/rokos/prod.env
"
