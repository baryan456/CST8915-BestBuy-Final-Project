#!/usr/bin/env bash
set -euo pipefail
: "${GITHUB_REPOSITORY:?Set GITHUB_REPOSITORY to the owner/repository of your submission repo}"
AZURE_REGION="${AZURE_REGION:-belgiumcentral}"
AZURE_RESOURCE_GROUP="${AZURE_RESOURCE_GROUP:-rg-cst8915-bestbuy}"
AZURE_CLUSTER="${AZURE_CLUSTER:-aks-cst8915-bestbuy}"
IDENTITY_NAME=bestbuy-github-deploy

az identity create -g "$AZURE_RESOURCE_GROUP" -n "$IDENTITY_NAME" -l "$AZURE_REGION" -o none
client_id="$(az identity show -g "$AZURE_RESOURCE_GROUP" -n "$IDENTITY_NAME" --query clientId -o tsv)"
principal_id="$(az identity show -g "$AZURE_RESOURCE_GROUP" -n "$IDENTITY_NAME" --query principalId -o tsv)"
aks_id="$(az aks show -g "$AZURE_RESOURCE_GROUP" -n "$AZURE_CLUSTER" --query id -o tsv)"
az identity federated-credential create -g "$AZURE_RESOURCE_GROUP" --identity-name "$IDENTITY_NAME" \
  -n github-main --issuer https://token.actions.githubusercontent.com \
  --subject "repo:${GITHUB_REPOSITORY}:ref:refs/heads/main" --audiences api://AzureADTokenExchange -o none
az role assignment create --assignee-object-id "$principal_id" --assignee-principal-type ServicePrincipal \
  --role 'Azure Kubernetes Service Cluster User Role' --scope "$aks_id" -o none
az role assignment create --assignee-object-id "$principal_id" --assignee-principal-type ServicePrincipal \
  --role 'Azure Kubernetes Service RBAC Writer' --scope "$aks_id/namespaces/bestbuy" -o none
printf 'AZURE_CLIENT_ID=%s\n' "$client_id"
az account show --query '{AZURE_TENANT_ID:tenantId,AZURE_SUBSCRIPTION_ID:id}' -o json
printf 'AZURE_RESOURCE_GROUP=%s\nAZURE_CLUSTER=%s\n' "$AZURE_RESOURCE_GROUP" "$AZURE_CLUSTER"
