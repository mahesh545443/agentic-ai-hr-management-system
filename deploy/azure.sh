#!/usr/bin/env bash
# Put the app on a public link with Azure Container Apps, or update it if it is already there.
# Run it in Azure Cloud Shell (https://shell.azure.com, choose Bash):
#
#   bash <(curl -fsSL https://raw.githubusercontent.com/mahesh545443/agentic-ai-hr-management-system/main/deploy/azure.sh)
#
# It creates one resource group with one app that stops when nobody uses it. It never creates a
# registry, a database or a log workspace, because those can cost money.
set -euo pipefail

IMAGE=${IMAGE:-ghcr.io/mahesh545443/agentic-ai-hr-management-system:latest}
GROUP=${GROUP:-hr-demo}
APP=${APP:-hr-assistant}
ENVIRONMENT=${ENVIRONMENT:-hr-env}
# Some accounts allow only some regions, so the next one is tried if one is refused.
REGIONS=${REGIONS:-"centralindia southeastasia eastus westeurope"}

say() { printf '\n\033[1m%s\033[0m\n' "$*"; }

command -v az >/dev/null || { echo "Run this in Azure Cloud Shell: https://shell.azure.com (choose Bash)."; exit 1; }
say "Using subscription: $(az account show --query name --output tsv)"

read -rsp "Paste your OpenAI key and press Enter (it stays hidden): " KEY </dev/tty
echo
KEY=$(printf '%s' "$KEY" | tr -d '[:space:]')
[[ $KEY == sk-* ]] || { echo "That does not look like an OpenAI key. It should start with sk-. Nothing was created."; exit 1; }

say "1 of 4  Preparing Azure (this can take a few minutes)"
az config set extension.use_dynamic_install=yes_without_prompt --only-show-errors
az provider register --namespace Microsoft.App --wait --only-show-errors

if az containerapp show --name "$APP" --resource-group "$GROUP" --only-show-errors >/dev/null 2>&1; then
  say "2 of 4  The app already exists, so it will be updated"
  az containerapp secret set --name "$APP" --resource-group "$GROUP" \
    --secrets "openai-key=$KEY" --only-show-errors --output none
  say "3 of 4  Starting the newest version"
  az containerapp update --name "$APP" --resource-group "$GROUP" --image "$IMAGE" \
    --revision-suffix "v$(date +%s)" --only-show-errors --output none
else
  if ! az group show --name "$GROUP" --only-show-errors >/dev/null 2>&1; then
    # The group only stores a name and a region. The app itself may run in another region.
    for region in $REGIONS; do
      az group create --name "$GROUP" --location "$region" --only-show-errors --output none && break
    done
  fi
  say "2 of 4  Creating the place where the app runs"
  if ! az containerapp env show --name "$ENVIRONMENT" --resource-group "$GROUP" --only-show-errors >/dev/null 2>&1; then
    created=""
    for region in $REGIONS; do
      echo "Trying $region"
      if az containerapp env create --name "$ENVIRONMENT" --resource-group "$GROUP" --location "$region" \
        --logs-destination none --only-show-errors --output none; then
        created=$region
        break
      fi
    done
    [[ $created ]] || { echo "Azure refused every region. Copy the last red message above and ask for help."; exit 1; }
  fi
  say "3 of 4  Starting the app"
  az containerapp create --name "$APP" --resource-group "$GROUP" --environment "$ENVIRONMENT" \
    --image "$IMAGE" --ingress external --target-port 8501 \
    --cpu 1 --memory 2Gi --min-replicas 0 --max-replicas 1 \
    --secrets "openai-key=$KEY" --env-vars "OPENAI_API_KEY=secretref:openai-key" \
    --only-show-errors --output none
fi

HOST=$(az containerapp show --name "$APP" --resource-group "$GROUP" \
  --query properties.configuration.ingress.fqdn --output tsv)
say "4 of 4  Waiting for the app to answer"
for _ in $(seq 40); do
  if [[ $(curl -s -m 20 "https://$HOST/_stcore/health" || true) == ok ]]; then
    say "Your app is live:  https://$HOST"
    exit 0
  fi
  sleep 5
done
echo "The app was created but has not answered yet. Try https://$HOST in a few minutes."
echo "To see what it is doing: az containerapp logs show --name $APP --resource-group $GROUP --follow"
exit 1
