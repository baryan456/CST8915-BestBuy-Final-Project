#!/usr/bin/env bash
set -euo pipefail
: "${STUDENT_SUFFIX:?Use the same STUDENT_SUFFIX as provision.sh}"
AZURE_RESOURCE_GROUP="${AZURE_RESOURCE_GROUP:-rg-cst8915-bestbuy}"
AZURE_CLUSTER="${AZURE_CLUSTER:-aks-cst8915-bestbuy}"
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

scratch="$(mktemp -d)"
trap 'rm -rf -- "$scratch"' EXIT
chmod 700 "$scratch"
export KUBECONFIG="$scratch/admin.kubeconfig"
az aks get-credentials -g "$AZURE_RESOURCE_GROUP" -n "$AZURE_CLUSTER" --admin --file "$KUBECONFIG" --output none
kubectl apply -f "$REPO_ROOT/Deployment Files/config.yaml"

read -rsp "Employee access key (at least 16 characters): " employee_key
printf '\n'
if (( ${#employee_key} < 16 )); then
  printf 'Enter a key of at least 16 characters.\n' >&2
  exit 1
fi
cosmos="$(az cosmosdb keys list -g "$AZURE_RESOURCE_GROUP" -n "cosmos-bestbuy-${STUDENT_SUFFIX}" \
  --type connection-strings --query 'connectionStrings[0].connectionString' -o tsv)"
broker="$(az servicebus namespace authorization-rule keys list -g "$AZURE_RESOURCE_GROUP" \
  --namespace-name "sb-bestbuy-${STUDENT_SUFFIX}" -n app-worker --query primaryConnectionString -o tsv)"
umask 077
printf 'COSMOS_CONNECTION_STRING=%s\nEMPLOYEE_KEY=%s\n' "$cosmos" "$employee_key" > "$scratch/storefront"
printf 'COSMOS_CONNECTION_STRING=%s\nSERVICE_BUS_CONNECTION_STRING=%s\n' "$cosmos" "$broker" > "$scratch/worker"
for component in storefront worker; do
  kubectl -n bestbuy create secret generic "$component-secrets" \
    --from-env-file="$scratch/$component" --dry-run=client -o yaml |
    kubectl apply --server-side -f -
done
