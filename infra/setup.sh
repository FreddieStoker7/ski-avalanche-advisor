#!/usr/bin/env bash
# One-time Azure setup for the ski and avalanche advisor (step 1: walking skeleton).
#
# Creates, in resource group rg-ski-advisor (Sweden Central):
#   1. a Container Registry: private storage for the app's Docker images
#   2. a Log Analytics workspace + Container Apps environment: where apps run, and their logs
#   3. the Container App: the running API, with a public HTTPS URL
#   4. a managed identity that GitHub Actions logs in as via OIDC, so no passwords are stored
# then prints the values to add as GitHub repo variables.
#
# Prerequisites:
#   - Azure CLI (brew install azure-cli), logged in with `az login`
#   - Owner on the subscription (needed to grant roles; true for a personal subscription)
#
# Usage, from anywhere in the repo:
#   bash infra/setup.sh          # asks before creating anything
#   bash infra/setup.sh --yes    # no prompt
#
# Safe to rerun: steps skip anything that already exists. To start completely clean:
#   az group delete --name rg-ski-advisor
#
# Not created here: the £20 budget alert. Add it in the portal (see README).

set -euo pipefail

# ---- Settings -------------------------------------------------------------
RG="rg-ski-advisor"
LOC="swedencentral"
GITHUB_REPO="FreddieStoker7/ski-avalanche-advisor"
LOG_WORKSPACE="log-ski-advisor"
ENVIRONMENT="cae-ski-advisor"
APP="ca-ski-advisor"
GITHUB_IDENTITY="id-ski-advisor-github"
IMAGE_REPO="ski-api"

SUBSCRIPTION_ID="$(az account show --query id --output tsv)"
SUBSCRIPTION_NAME="$(az account show --query name --output tsv)"
TENANT_ID="$(az account show --query tenantId --output tsv)"

# Registry names are global across all of Azure, so add a suffix derived from the
# subscription ID: unique to you, but the same every time this script runs.
ACR_NAME="skiadvisor$(printf '%s' "$SUBSCRIPTION_ID" | shasum | cut -c1-6)"
ACR_SERVER="$ACR_NAME.azurecr.io"

# az acr build needs the repo root as its build context (where the Dockerfile is).
cd "$(dirname "$0")/.."

step() { printf '\n==> %s\n' "$*"; }

echo "Subscription: $SUBSCRIPTION_NAME ($SUBSCRIPTION_ID)"
echo "Will create:  $RG in $LOC (registry $ACR_NAME, app $APP)"
if [[ "${1:-}" != "--yes" ]]; then
  read -r -p "Create these billable resources in this subscription? [y/N] " answer
  [[ "$answer" == [yY] ]] || { echo "Aborted."; exit 1; }
fi

# ---- 0. Prep --------------------------------------------------------------
step "Installing the containerapp CLI extension and registering resource providers"
az extension add --name containerapp --upgrade --only-show-errors
for namespace in Microsoft.App Microsoft.OperationalInsights \
                 Microsoft.ContainerRegistry Microsoft.ManagedIdentity; do
  az provider register --namespace "$namespace" --wait
done

# ---- Resource group: the folder everything else lives in --------------------
step "Resource group $RG"
az group create --name "$RG" --location "$LOC" --output none
RG_ID="$(az group show --name "$RG" --query id --output tsv)"

# ---- 1. Container Registry ------------------------------------------------
# Standard tier, because that's the tier a new Azure free account includes free for
# 12 months (1 registry, 100 GB). Basic (~£4/month) is NOT covered by the offer.
# After 12 months Standard is billed at several times the Basic price, so before
# then downgrade with:  az acr update --name <registry> --sku Basic
# (or delete the resource group). See README: Costs.
# Admin user off: everything signs in with an identity instead.
step "Container Registry $ACR_NAME"
if ! az acr show --name "$ACR_NAME" --output none 2>/dev/null; then
  az acr create --resource-group "$RG" --name "$ACR_NAME" --location "$LOC" \
    --sku Standard --admin-enabled false --output none
fi
ACR_ID="$(az acr show --name "$ACR_NAME" --query id --output tsv)"

# ---- 2. Log Analytics + Container Apps environment --------------------------
# The environment is free on the consumption plan. Logs go to the workspace
# (the first 5 GB a month are free, far more than this app will write).
step "Log Analytics workspace $LOG_WORKSPACE"
az monitor log-analytics workspace create --resource-group "$RG" \
  --workspace-name "$LOG_WORKSPACE" --location "$LOC" --output none

step "Container Apps environment $ENVIRONMENT"
if ! az containerapp env show --resource-group "$RG" --name "$ENVIRONMENT" --output none 2>/dev/null; then
  LOG_ID="$(az monitor log-analytics workspace show --resource-group "$RG" \
    --workspace-name "$LOG_WORKSPACE" --query customerId --output tsv)"
  LOG_KEY="$(az monitor log-analytics workspace get-shared-keys --resource-group "$RG" \
    --workspace-name "$LOG_WORKSPACE" --query primarySharedKey --output tsv)"
  az containerapp env create --resource-group "$RG" --name "$ENVIRONMENT" --location "$LOC" \
    --logs-workspace-id "$LOG_ID" --logs-workspace-key "$LOG_KEY" --output none
fi

# ---- 3. Container App -----------------------------------------------------
# The app must start from a real image, so build a first one in Azure. az acr build
# builds as linux/amd64 (what Container Apps runs), which a local build on an
# Apple Silicon Mac would not. After this, GitHub Actions builds every image.
#
# If az acr build is refused (some free-trial subscriptions block ACR Tasks),
# start Docker Desktop and run these instead, then rerun this script:
#   az acr login --name <registry name printed above>
#   docker buildx build --platform linux/amd64 --push \
#     --tag <registry name>.azurecr.io/ski-api:bootstrap .
step "Container App $APP"
if ! az containerapp show --resource-group "$RG" --name "$APP" --output none 2>/dev/null; then
  if ! az acr repository show --name "$ACR_NAME" --image "$IMAGE_REPO:bootstrap" --output none 2>/dev/null; then
    step "Building the first image in Azure (takes a few minutes)"
    az acr build --registry "$ACR_NAME" --image "$IMAGE_REPO:bootstrap" --platform linux/amd64 .
  fi

  # --registry-identity system gives the app its own identity and grants it AcrPull,
  # so it pulls images without a registry password.
  # min-replicas 0 = scale to zero when idle (~£0); the first request after a quiet
  # spell waits a few seconds while a copy starts.
  az containerapp create --resource-group "$RG" --name "$APP" \
    --environment "$ENVIRONMENT" \
    --image "$ACR_SERVER/$IMAGE_REPO:bootstrap" \
    --registry-server "$ACR_SERVER" --registry-identity system \
    --ingress external --target-port 8000 \
    --cpu 0.25 --memory 0.5Gi \
    --min-replicas 0 --max-replicas 1 \
    --output none
fi
FQDN="$(az containerapp show --resource-group "$RG" --name "$APP" \
  --query properties.configuration.ingress.fqdn --output tsv)"

# ---- 4. Identity for GitHub Actions (OIDC, no stored secrets) ---------------
# GitHub gives each workflow run a short-lived signed token. The federated credential
# tells Azure to accept tokens from this repo's main branch only, in exchange for a
# short-lived Azure token for this identity.
step "Managed identity $GITHUB_IDENTITY for GitHub Actions"
az identity create --resource-group "$RG" --name "$GITHUB_IDENTITY" --location "$LOC" --output none
GITHUB_CLIENT_ID="$(az identity show --resource-group "$RG" --name "$GITHUB_IDENTITY" \
  --query clientId --output tsv)"
GITHUB_PRINCIPAL_ID="$(az identity show --resource-group "$RG" --name "$GITHUB_IDENTITY" \
  --query principalId --output tsv)"

if ! az identity federated-credential show --resource-group "$RG" \
    --identity-name "$GITHUB_IDENTITY" --name github-main --output none 2>/dev/null; then
  az identity federated-credential create --resource-group "$RG" \
    --identity-name "$GITHUB_IDENTITY" --name github-main \
    --issuer "https://token.actions.githubusercontent.com" \
    --subject "repo:$GITHUB_REPO:ref:refs/heads/main" \
    --audiences "api://AzureADTokenExchange" \
    --output none
fi

# Only the rights the pipeline needs: push images, and update resources in this group.
step "Granting the GitHub identity AcrPush on the registry and Contributor on $RG"
az role assignment create --assignee-object-id "$GITHUB_PRINCIPAL_ID" \
  --assignee-principal-type ServicePrincipal --role AcrPush --scope "$ACR_ID" --output none
az role assignment create --assignee-object-id "$GITHUB_PRINCIPAL_ID" \
  --assignee-principal-type ServicePrincipal --role Contributor --scope "$RG_ID" --output none

# ---- Output ---------------------------------------------------------------
cat <<EOF

==> Done.

App URL:  https://$FQDN
Check it: curl https://$FQDN/health

Add these as GitHub repo variables (Settings -> Secrets and variables -> Actions -> Variables):

  AZURE_CLIENT_ID=$GITHUB_CLIENT_ID
  AZURE_TENANT_ID=$TENANT_ID
  AZURE_SUBSCRIPTION_ID=$SUBSCRIPTION_ID
  RESOURCE_GROUP=$RG
  ACR_NAME=$ACR_NAME
  CONTAINER_APP=$APP

Or, with the GitHub CLI (brew install gh, then gh auth login):

  gh variable set AZURE_CLIENT_ID --repo $GITHUB_REPO --body $GITHUB_CLIENT_ID
  gh variable set AZURE_TENANT_ID --repo $GITHUB_REPO --body $TENANT_ID
  gh variable set AZURE_SUBSCRIPTION_ID --repo $GITHUB_REPO --body $SUBSCRIPTION_ID
  gh variable set RESOURCE_GROUP --repo $GITHUB_REPO --body $RG
  gh variable set ACR_NAME --repo $GITHUB_REPO --body $ACR_NAME
  gh variable set CONTAINER_APP --repo $GITHUB_REPO --body $APP

Then add the £20 budget alert in the portal (see README).

REMINDER: registry $ACR_NAME is on the Standard tier, free for 12 months from when
you signed up for your Azure free account. Before that date, downgrade it with
  az acr update --name $ACR_NAME --sku Basic
or delete everything with: az group delete --name $RG
EOF
