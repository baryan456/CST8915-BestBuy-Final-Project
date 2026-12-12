#!/usr/bin/env bash
set -euo pipefail
: "${STUDENT_SUFFIX:?Set STUDENT_SUFFIX to a globally unique lowercase suffix, such as aryan4831}"
AZURE_REGION="${AZURE_REGION:-belgiumcentral}"
AKS_NODE_SIZE="${AKS_NODE_SIZE:-Standard_D4als_v6}"
AZURE_RESOURCE_GROUP="${AZURE_RESOURCE_GROUP:-rg-cst8915-bestbuy}"
AZURE_CLUSTER="${AZURE_CLUSTER:-aks-cst8915-bestbuy}"
COSMOS_ACCOUNT="cosmos-bestbuy-${STUDENT_SUFFIX}"
BUS_NAMESPACE="sb-bestbuy-${STUDENT_SUFFIX}"
WORKSPACE="logs-bestbuy-${STUDENT_SUFFIX}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

az account show --query '{subscription:name,id:id}' -o table
az group create -n "$AZURE_RESOURCE_GROUP" -l "$AZURE_REGION" --output none
az cosmosdb create -g "$AZURE_RESOURCE_GROUP" -n "$COSMOS_ACCOUNT" \
  --locations regionName="$AZURE_REGION" failoverPriority=0 isZoneRedundant=False \
  --capabilities EnableServerless --output none
az cosmosdb sql database create -g "$AZURE_RESOURCE_GROUP" -a "$COSMOS_ACCOUNT" -n BestBuy --output none
az cosmosdb sql container create -g "$AZURE_RESOURCE_GROUP" -a "$COSMOS_ACCOUNT" -d BestBuy \
  -n Orders -p /id --output none
az servicebus namespace create -g "$AZURE_RESOURCE_GROUP" -n "$BUS_NAMESPACE" \
  -l "$AZURE_REGION" --sku Basic --output none
az servicebus queue create -g "$AZURE_RESOURCE_GROUP" --namespace-name "$BUS_NAMESPACE" \
  -n order-work --lock-duration PT1M --max-delivery-count 10 --output none
az servicebus namespace authorization-rule create -g "$AZURE_RESOURCE_GROUP" \
  --namespace-name "$BUS_NAMESPACE" -n app-worker --rights Listen Send --output none
az monitor log-analytics workspace create -g "$AZURE_RESOURCE_GROUP" -n "$WORKSPACE" \
  -l "$AZURE_REGION" --sku PerGB2018 --retention-time 30 --output none
workspace_id="$(az monitor log-analytics workspace show -g "$AZURE_RESOURCE_GROUP" -n "$WORKSPACE" --query id -o tsv)"
az aks create -g "$AZURE_RESOURCE_GROUP" -n "$AZURE_CLUSTER" -l "$AZURE_REGION" \
  --tier free --node-count 1 --node-vm-size "$AKS_NODE_SIZE" \
  --node-osdisk-type Managed --node-osdisk-size 32 \
  --network-plugin azure --network-plugin-mode overlay --outbound-type loadBalancer \
  --enable-managed-identity --enable-aad --enable-azure-rbac --generate-ssh-keys --output none
az aks enable-addons -g "$AZURE_RESOURCE_GROUP" -n "$AZURE_CLUSTER" --addon monitoring \
  --workspace-resource-id "$workspace_id" \
  --data-collection-settings "$REPO_ROOT/Deployment Files/analytics-settings.json" --output none
printf 'Resources created in %s. Log Analytics workspace %s.\n' "$AZURE_RESOURCE_GROUP" "$WORKSPACE"
