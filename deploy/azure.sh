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

state_of_app() {
  az containerapp show --name "$APP" --resource-group "$GROUP" \
    --query properties.provisioningState --output tsv --only-show-errors 2>/dev/null || true
}

# Delete only what a failed attempt left behind. The app keeps no data that matters.
remove_broken_app() {
  local state
  state=$(state_of_app)
  if [[ $state && $state != Succeeded ]]; then
    echo "Removing the unfinished app (state: $state)"
    az containerapp delete --name "$APP" --resource-group "$GROUP" --yes --only-show-errors --output none || true
  fi
}

create_environment() { # name, region
  az containerapp env create --name "$1" --resource-group "$GROUP" --location "$2" \
    --logs-destination none --only-show-errors --output none
}

create_app() { # environment. Azure sometimes answers with an internal error, so try three times.
  local attempt
  for attempt in 1 2 3; do
    if az containerapp create --name "$APP" --resource-group "$GROUP" --environment "$1" \
      --image "$IMAGE" --ingress external --target-port 8501 \
      --cpu 1 --memory 2Gi --min-replicas 0 --max-replicas 1 \
      --secrets "openai-key=$KEY" --env-vars "OPENAI_API_KEY=secretref:openai-key" \
      --only-show-errors --output none && [[ $(state_of_app) == Succeeded ]]; then
      return 0
    fi
    echo "Attempt $attempt of 3 did not work."
    remove_broken_app
    if [[ $attempt != 3 ]]; then sleep "${RETRY_SECONDS:-30}"; fi
  done
  return 1
}

if [[ $(state_of_app) == InProgress ]]; then
  echo "Azure is still working on the app from the last run. Wait two minutes, then run this again."
  exit 1
fi
remove_broken_app

if [[ $(state_of_app) == Succeeded ]]; then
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
  done="" tried=""
  # An earlier run may have made this already.
  read -r old old_region <<<"$(az containerapp env list --resource-group "$GROUP" \
    --query "[0].[name, location]" --output tsv --only-show-errors 2>/dev/null || true)"
  if [[ $old ]]; then
    echo "Using $old in $old_region"
    say "3 of 4  Starting the app"
    if create_app "$old"; then done=1; else tried=$(tr '[:upper:]' '[:lower:]' <<<"${old_region// /}"); fi
  fi

  for region in $REGIONS; do
    if [[ $done ]]; then break; fi
    if [[ $region == "$tried" ]]; then continue; fi
    if [[ $old ]]; then
      echo "Removing the empty $old, because free accounts allow few of them"
      az containerapp env delete --name "$old" --resource-group "$GROUP" --yes --only-show-errors --output none || true
      old=""
    fi
    say "Trying $region"
    if create_environment "$ENVIRONMENT-$region" "$region"; then
      say "3 of 4  Starting the app"
      old="$ENVIRONMENT-$region"
      if create_app "$old"; then done=1; fi
    fi
  done
  if [[ ! $done ]]; then
    echo "Azure refused every region. Send a screenshot of the red messages above."
    exit 1
  fi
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
