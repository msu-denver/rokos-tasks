#!/usr/bin/env bash
# File: go-live.sh
# Description: Turns on live LLM mode for the deployed refill job. A
#     HUMAN runs this, never an agent (.agents/llm-policy.md). It gives the
#     VM's managed identity a chat-completions-only role on the OpenAI
#     resource (no API key exists anywhere), then sets
#     LLM_MODE=live and CONFIRM_LIVE=yes for the refill job only. The
#     budget caps stay in force; stop-live.sh turns it off again.
# Author(s): Tyler Black
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
source "$HERE/settings.sh"

# Typed by a person: piped input (an agent, a script) is refused.
[[ -t 0 ]] || { echo "go-live.sh needs a person at a terminal." >&2; exit 1; }
read -r -p "Turn on live LLM spending for https://$SITE_HOST? [type yes] " ok
[[ "$ok" == "yes" ]] || { echo "Not changed."; exit 1; }

principal="$(az vm show -g "$RG" -n "$VM" --query identity.principalId -o tsv)"
openai_id="$(az cognitiveservices account show -g "$OPENAI_RG" \
  -n "$OPENAI_ACCOUNT" --query id -o tsv)"
endpoint="$(az cognitiveservices account show -g "$OPENAI_RG" \
  -n "$OPENAI_ACCOUNT" --query properties.endpoint -o tsv)"

# Chat completions only: the built-in OpenAI User role would also allow
# embeddings, images, and other billable calls the game never makes.
role="Rokos Tasks OpenAI Chat $SUFFIX"
if [[ -z "$(az role definition list --name "$role" --scope "$openai_id" \
    --query '[0].id' -o tsv)" ]]; then
  az role definition create -o none --role-definition "{
    \"Name\": \"$role\",
    \"Description\": \"Roko's Tasks: chat completions on one Azure OpenAI account\",
    \"Actions\": [],
    \"DataActions\": [
      \"Microsoft.CognitiveServices/accounts/OpenAI/deployments/chat/completions/action\"],
    \"AssignableScopes\": [\"$openai_id\"]
  }"
  sleep 20
fi
if [[ -z "$(az role assignment list --assignee "$principal" --scope "$openai_id" \
    --role "$role" --query '[0].id' -o tsv)" ]]; then
  az role assignment create --assignee-object-id "$principal" \
    --assignee-principal-type ServicePrincipal \
    --role "$role" --scope "$openai_id" -o none
fi

az vm start -g "$RG" -n "$VM" -o none
# run-command reports success whatever the script does: require a marker.
out="$(az vm run-command invoke -g "$RG" -n "$VM" --command-id RunShellScript \
  --query 'value[0].message' -o tsv --scripts "
set -e
sed -i -e 's#^LLM_MODE=.*#LLM_MODE=live#' \
  -e 's#^CONFIRM_LIVE=.*#CONFIRM_LIVE=yes#' \
  -e 's#^AZURE_OPENAI_ENDPOINT=.*#AZURE_OPENAI_ENDPOINT=$endpoint#' \
  -e 's#^AZURE_OPENAI_AUTH=.*#AZURE_OPENAI_AUTH=managed-identity#' \
  /etc/rokos/prod.env
# sed changes only lines that exist: check every one it had to set.
grep -qx 'LLM_MODE=live' /etc/rokos/prod.env
grep -qx 'CONFIRM_LIVE=yes' /etc/rokos/prod.env
grep -qx 'AZURE_OPENAI_ENDPOINT=$endpoint' /etc/rokos/prod.env
grep -qx 'AZURE_OPENAI_AUTH=managed-identity' /etc/rokos/prod.env
/opt/rokos/deploy/azure/vm/compose.sh up -d refill
/opt/rokos/deploy/azure/vm/compose.sh exec -T refill printenv LLM_MODE \
  | grep -qx live
grep -E '^(LLM_MODE|LLM_.*BUDGET|AZURE_OPENAI_AUTH)=' /etc/rokos/prod.env
echo ROKOS-LIVE-ON-5d21
")"
echo "$out"
grep -qx "ROKOS-LIVE-ON-5d21" <<<"$out" || { echo "Going live failed." >&2; exit 1; }
echo "Live. Role changes can take a few minutes to reach Azure OpenAI;"
echo "the refill job retries every minute. Watch it with:"
echo "  az vm run-command invoke -g $RG -n $VM --command-id RunShellScript \\"
echo "    --scripts '/opt/rokos/deploy/azure/vm/compose.sh logs --tail 30 refill'"
