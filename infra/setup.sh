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
#   - Docker Desktop running (to build the first image; see step 3)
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

# The image build needs the repo root as its context (where the Dockerfile is).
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
# The app must start from a real image, so the script pushes a first one to the
# registry. It must be built for linux/amd64 (the chip type Container Apps runs on),
# not the Mac's arm64. After this, GitHub Actions builds every image.
#
# Preferred: build with local Docker Desktop, emulating amd64. This works on any
# subscription. Fallback when Docker isn't running: build in Azure with az acr build,
# which Free Trial and other credit-funded subscriptions usually refuse
# (TasksOperationsNotAllowed).
step "Container App $APP"
if ! az containerapp show --resource-group "$RG" --name "$APP" --output none 2>/dev/null; then
  if ! az acr repository show --name "$ACR_NAME" --image "$IMAGE_REPO:bootstrap" --output none 2>/dev/null; then
    if docker info >/dev/null 2>&1; then
      step "Building the first image locally for linux/amd64 and pushing it (a few minutes)"
      az acr login --name "$ACR_NAME"
      # --provenance/--sbom off: push a plain single-platform image, no attestation extras.
      docker buildx build --platform linux/amd64 --provenance=false --sbom=false \
        --tag "$ACR_SERVER/$IMAGE_REPO:bootstrap" --push .
    else
      step "Docker isn't running: trying to build the first image in Azure instead"
      if ! az acr build --registry "$ACR_NAME" --image "$IMAGE_REPO:bootstrap" \
          --platform linux/amd64 .; then
        echo "Azure refused the build (usual on Free Trial subscriptions)."
        echo "Start Docker Desktop, wait for it to be ready, then rerun: bash infra/setup.sh"
        exit 1
      fi
    fi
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

# GitHub's token names the repo with fixed numeric IDs as well as names
# (owner@<id>/repo@<id>), so a renamed or re-created repo can't match. Look the IDs
# up from GitHub's public API (works because the repo is public). If a login ever
# fails with "No matching federated identity record", the error shows the subject
# GitHub sent; compare it with this one.
read -r GITHUB_OWNER_ID GITHUB_REPO_ID < <(
  curl --fail --silent --show-error "https://api.github.com/repos/$GITHUB_REPO" |
    python3 -c 'import json, sys; d = json.load(sys.stdin); print(d["owner"]["id"], d["id"])'
)
GITHUB_SUBJECT="repo:${GITHUB_REPO%%/*}@$GITHUB_OWNER_ID/${GITHUB_REPO##*/}@$GITHUB_REPO_ID:ref:refs/heads/main"

# Create the trust rule, or bring an existing one up to date.
if az identity federated-credential show --resource-group "$RG" \
    --identity-name "$GITHUB_IDENTITY" --name github-main --output none 2>/dev/null; then
  credential_action=update
else
  credential_action=create
fi
az identity federated-credential "$credential_action" --resource-group "$RG" \
  --identity-name "$GITHUB_IDENTITY" --name github-main \
  --issuer "https://token.actions.githubusercontent.com" \
  --subject "$GITHUB_SUBJECT" \
  --audiences "api://AzureADTokenExchange" \
  --output none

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
