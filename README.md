# Best Buy Cloud Store

CST8915 final project · Aryan Banoth

A customer orders electronics and tracks the order by ID. An employee uses the fulfillment desk to approve ready orders. A manager uses Azure Log Analytics to see which products generated the most fulfilled sales revenue.

## Architecture

```mermaid
flowchart TB
    Customer["Customer"] --> Storefront["Storefront and employee desk"]
    Employee["Employee"] --> Storefront
    subgraph AKS["Azure Kubernetes Service"]
        Storefront
        Worker["Fulfillment worker"]
    end
    Storefront -->|"Create, view, and request fulfillment"| Cosmos["Cosmos DB for NoSQL"]
    Worker -->|"Find pending work and update status"| Cosmos
    Worker -->|"Publish commands"| Bus["Azure Service Bus queue"]
    Bus -->|"Deliver commands"| Worker
    Worker -->|"Log fulfilled orders as JSON"| Monitor["Azure Monitor Log Analytics"]
    Manager["Manager"] -->|"Query fulfilled sales"| Monitor
    GitHub["GitHub Actions"] -->|"Build and push images"| Hub["Docker Hub"]
    GitHub -->|"Apply and verify deployments"| AKS
    Hub -->|"Pull commit-tagged images"| AKS
```

1. The storefront writes a `pending` order to Cosmos DB and responds with its ID. The server sets the SKU price in integer cents. Reusing the ID with the same cart returns the existing order.
2. The worker publishes a Service Bus command for each pending order. The worker consumes the command in PeekLock mode and changes the Cosmos record to `ready`. The status doubles as a durable dispatch record, so the worker can retry publishing after a broker outage.
3. The employee requests fulfillment. The storefront sets `fulfillment_requested`, the worker publishes a second command, and the worker sets `fulfilled` and records a UTC timestamp. Cosmos ETags guard state changes. The worker writes the fulfillment event before acknowledging the queue message. KQL deduplicates replayed events by order ID.
4. Azure Monitor Container Insights sends the worker’s JSON events to the workspace. Log Analytics sums fulfilled orders, units and revenue by SKU for the last 24 hours. Cosmos DB remains the source for order status. Container log ingestion can lag, and a collection outage can make the report incomplete until the missing events are reconciled.

## Azure service choices and trade-offs

| Azure service | Choice and trade-off |
| --- | --- |
| AKS Free cluster management | Runs two independently deployable containers and satisfies the Kubernetes requirement. A single Linux node keeps demo cost down. Standard tier provides a financially backed control-plane uptime SLA, and multiple nodes would reduce workload downtime. |
| Azure Service Bus Basic | A managed queue separates HTTP requests from the work and supports PeekLock and a dead-letter queue. The worker handles duplicate delivery. Standard adds topics and duplicate detection for applications with multiple event subscribers. |
| Azure Cosmos DB for NoSQL Serverless | Persists orders and supports point reads using the ID plus conditional updates with ETags. Serverless suits intermittent student demo traffic. A polling worker adds requests even when idle. At higher traffic, compare provisioned throughput and a change feed. |
| Azure Monitor Container Insights and Log Analytics | Uses KQL to aggregate real app events with the same Azure service that ingests AKS logs. This limits the number of services and avoids maintaining a separate event ingestion pipeline. A dedicated streaming pipeline would offer more control for lower-latency business reporting. |
| Managed disk and virtual networking | A managed node disk keeps the operating system separate from order storage. The Standard Load Balancer and one public IP provide outbound cluster connectivity. The storefront is accessed by a local port-forward. A public retail site would need HTTPS ingress, individual employee identities and appropriate network controls. |
| Microsoft Entra ID and managed identity | GitHub Actions uses OpenID Connect and a namespace-scoped deployment role. The prototype uses Kubernetes Secrets for runtime connection strings. Workload Identity and data-plane roles would allow those strings to be removed in a production deployment. |

## Estimated monthly cost at 10,000 orders

**Belgium Central, CA$249.42 per month**, before taxes and student credits. Rates were retrieved on December 12, 2026 using the [Azure Retail Prices API in CAD](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices). Dollar amounts are shown rounded to cents. The estimate assumes 730 hours, one on-demand Linux node, 10,000 placed and fulfilled orders, 1 GB of average Cosmos storage including indexes, 5 million request units, one outbound rule, 10 GB processed, and 6 GB of retained billable-ingestion volume before the 5 GB monthly Analytics Logs allowance. The allowance is assumed available to this billing account. If it is already consumed, the same usage costs **CA$270.83 per month**. The order volume is an estimation scenario.

| Service and meter | Monthly calculation in CAD | CAD/month |
| --- | ---: | ---: |
| [AKS Free cluster management](https://learn.microsoft.com/azure/aks/free-standard-pricing-tiers) | Free control plane | 0.00 |
| [Azure Virtual Machines](https://azure.microsoft.com/en-ca/pricing/details/virtual-machines/linux/), Linux Standard_D4als_v6 | 730 × 0.2777 | 202.72 |
| [Azure Managed Disks](https://azure.microsoft.com/en-ca/pricing/details/managed-disks/), Premium SSD P4 LRS | 1 × 8.3129 | 8.31 |
| [Azure Load Balancer](https://azure.microsoft.com/en-ca/pricing/details/load-balancer/), regional Standard | 730 × 0.0358 + 10 GB × 0.0072, using the public global retail meter for regional Standard | 26.21 |
| [Azure Virtual Network and IP addresses](https://azure.microsoft.com/en-ca/pricing/details/ip-addresses/), Standard static IPv4 | 730 × 0.0072 | 5.26 |
| [Azure Bandwidth](https://azure.microsoft.com/en-ca/pricing/details/bandwidth/) | Up to 10 GB internet egress, within the first 100 GB allowance | 0.00 |
| [Azure Service Bus](https://azure.microsoft.com/en-ca/pricing/details/service-bus/), Basic | 1.5 million operations × 0.0716 per million | 0.11 |
| [Azure Cosmos DB](https://azure.microsoft.com/en-ca/pricing/details/cosmos-db/), serverless | 5 million RU × 0.4366 per million + 1 GB × 0.3579 | 2.54 |
| [Azure Monitor Log Analytics](https://azure.microsoft.com/en-ca/pricing/details/monitor/), PAYG Analytics Logs | (6 − 5) GB × 4.2802, workspace retains 30 days | 4.28 |
| Microsoft Entra ID managed identity | Azure resource identity operation has no separate charge in this estimate | 0.00 |
| **Total** | **Sum before rounding individual lines** | **249.42** |

The broker budget includes two commands per order, settlement, retries and idle receive requests. The worker checks Cosmos for dispatchable orders every 10 seconds, or about 263,000 checks per month. The 5 million RU estimate also covers app reads, indexed queries, updates and readiness checks. Measure actual RU consumption and ingestion after deployment. GitHub and Docker Hub are external to the Azure estimate.

## Deployment

Use a Bash terminal such as Git Bash on Windows or Azure Cloud Shell for the Azure scripts. Use Azure CLI and kubectl, a subscription that can provision the listed services, and access to assign Azure roles on the AKS cluster. For the demo port-forward, use kubectl on the computer running your browser.

### 1. Provision and configure Azure

From the repository root:

```bash
az account show -o table
export STUDENT_SUFFIX=aryan4831  # Change if either global name is taken.
export GITHUB_OIDC_SUBJECT='repo:baryan456@329761340/CST8915-BestBuy-Final-Project@1494318572:ref:refs/heads/main'
bash scripts/provision.sh
bash scripts/bootstrap.sh
bash scripts/configure-oidc.sh
```

The scripts default to Belgium Central. AKS uses one Linux `Standard_D4als_v6` node. The default Azure resource group is `rg-cst8915-bestbuy` and the AKS cluster is `aks-cst8915-bestbuy`. The provisioning script creates a managed Service Bus queue, serverless Cosmos container partitioned on `/id`, a Log Analytics workspace, and a monitored AKS cluster. The bootstrap script prompts for an employee key, applies [the namespace and ConfigMap](Deployment%20Files/config.yaml), and creates two Kubernetes Secrets using the Azure connection strings. Keep the employee key available for the demo.

### 2. Enable CI/CD

Create two public Docker Hub repositories for the images. Create a Docker Hub personal access token with write permission and add it as GitHub Actions secret `DOCKERHUB_TOKEN`. In GitHub repository **Settings → Secrets and variables → Actions → Variables**, add these values:

| Repository variable | Value |
| --- | --- |
| `DOCKERHUB_USERNAME` | Your Docker Hub username, historically `baryan456` |
| `AZURE_CLIENT_ID` | Printed by `scripts/configure-oidc.sh` |
| `AZURE_TENANT_ID` | Printed by `scripts/configure-oidc.sh` |
| `AZURE_SUBSCRIPTION_ID` | Printed by `scripts/configure-oidc.sh` |
| `AZURE_RESOURCE_GROUP` | `rg-cst8915-bestbuy` or your chosen group |
| `AZURE_CLUSTER` | `aks-cst8915-bestbuy` or your chosen cluster |
| `DEPLOY_ENABLED` | `true` after the AKS bootstrap and GitHub settings are ready |

In GitHub **Actions**, run **Storefront** and **Fulfillment worker** on `main`. Each tests the workflow, builds a Docker image, publishes a commit-SHA tag, and verifies the AKS rollout. Both deployments below published a commit-tagged image and reported one ready replica on AKS.

| Component | Source | Docker Hub image | Successful build-and-deploy run |
| --- | --- | --- | --- |
| Storefront | [app/](app/) | [baryan456/bestbuy-storefront @ 28555ae](https://hub.docker.com/r/baryan456/bestbuy-storefront/tags?name=28555ae327cd196aba1cf294c415a92f0836600e) | [Storefront deployment, attempt 3](https://github.com/baryan456/CST8915-BestBuy-Final-Project/actions/runs/49033012029/attempts/3) |
| Fulfillment worker | [worker/](worker/) | [baryan456/bestbuy-fulfillment-worker @ 28555ae](https://hub.docker.com/r/baryan456/bestbuy-fulfillment-worker/tags?name=28555ae327cd196aba1cf294c415a92f0836600e) | [Fulfillment worker deployment](https://github.com/baryan456/CST8915-BestBuy-Final-Project/actions/runs/49033664394) |

### 3. Open the deployed storefront

On your local terminal:

```bash
az aks get-credentials -g rg-cst8915-bestbuy -n aks-cst8915-bestbuy --admin
kubectl -n bestbuy get deployments,pods,services
kubectl -n bestbuy port-forward svc/storefront 8080:80
```

Open [the storefront on localhost](http://localhost:8080). Place an order, copy its ID, and check its status. When it is ready, enter the employee key in the employee desk and fulfill it. Check the same ID until it says **Fulfilled**. In Azure Cosmos DB Data Explorer, open **BestBuy → Orders → Items** and find the record by that ID. The local port-forward attaches to a pod and may need to be restarted after a rollout.

## Validate the analytics

With the port-forward running in a separate terminal:

```bash
python scripts/demo.py
kubectl -n bestbuy logs deployment/fulfillment-worker --tail=30
```

The script places five small orders, fulfills four, leaves one monitor order ready, and writes the order IDs and expected totals to `demo-evidence.json`. The table below shows the Azure Log Analytics result. It matches the expected totals calculated from the stored order quantities and prices.

| SKU | Fulfilled orders | Units | Revenue |
| --- | ---: | ---: | ---: |
| keyboard | 3 | 4 | CA$359.96 |
| monitor | 2 | 3 | CA$749.99 |
| headphones | 2 | 2 | CA$259.98 |
| **Total** | **7** | **9** | **CA$1369.91** |

1. In Azure, open the project Log Analytics workspace and choose **Logs**. Open [the KQL query](analytics/fulfilled-sales.kql), replace its `ValidationOrderIds` declaration with the line printed by the script, and run it. Use a portal time picker of at least two days. Allow time for new workspace logs to arrive.
2. Compare the results with the local evidence file and confirm the unfulfilled monitor order did not contribute its CA$499.98. Its Cosmos DB record should still say `ready`.
3. Save the live query result, the relevant Cosmos DB records, and the worker log from the same batch for the pitch. Restore the empty list to see the manager’s last-24-hour view.

**Verified in Azure on December 12, 2026.** Both deployments reported `1/1` ready replicas. The controlled batch placed five orders through the deployed storefront and fulfilled four through the employee endpoint. I used the five IDs below in the Azure Log Analytics query and independently queried the same Cosmos DB records. The fulfilled records matched the KQL totals for all three SKUs. The fifth order (`f0582fc8-b736-4ef1-bf89-2a159f745429`) was still `ready`, had no fulfillment timestamp, and its CA$499.98 was excluded.

```kusto
let ValidationOrderIds = dynamic(["0c0d56a6-19ac-48eb-b7be-5cd74636ead2","979f621f-e435-40c0-9905-901cdaf90543","09498367-c03e-40c9-b914-24e11aad2d24","e389df50-dd24-4bef-a521-d9cfbddc2b0d","f0582fc8-b736-4ef1-bf89-2a159f745429"]);
```

Three local tests also passed, covering authorization, repeated placement, duplicate broker delivery, and malformed commands.

## Troubleshooting

The first Storefront deploy failed at Azure sign-in with `AADSTS700213`. Its GitHub token had an immutable subject that included the repository owner ID and repository ID. I compared that subject with the Azure federated credential, corrected the credential for `main`, and reran the deployment. Both workflows then authenticated and completed their AKS rollouts.

The original Canada Central plan used `Standard_D2s_v5`. The SKU check returned `NotAvailableForSubscription`, and the DSv5 family had zero vCPU quota. I checked AKS versions and VM availability in Belgium Central, then verified 10 available regional vCPUs and 10 available Dalv6 family vCPUs. I switched the provisioning defaults and repriced the estimate for a four-vCPU `Standard_D4als_v6` node.

The worker can receive the same fulfillment command more than once when the database commit succeeds before queue settlement. I replayed that case in the local verification and checked that Cosmos kept the original fulfillment timestamp. The log records contained the same order ID and amount. The query groups by order ID before summing revenue.

If an AKS order stays at `pending`, check `kubectl -n bestbuy logs deployment/fulfillment-worker`, then check the Service Bus active and dead-letter message counts. A pending Cosmos order with an empty queue helps isolate publishing and connection issues. If a record is fulfilled and the KQL result is empty, check the worker’s stdout and the AKS monitoring add-on. The workspace query can lag behind container logs.

## Manager pitch

YouTube link pending. See [the recording outline](PITCH.md) for the live demo sequence. Keep the recording under 15 minutes.

## Starter code and AI disclosure

I chose an original two-component Flask and Python architecture. The [course assignment](https://github.com/ramymohamed10/26F_Final_Project_Assignment) permits the Pet Store starting point. This repository uses an original implementation with no Pet Store source files.

[OpenAI ChatGPT](https://chatgpt.com/) was used on December 12, 2026 to draft the architecture, application code, Azure scripts, GitHub Actions workflows, tests, analytics query, cost model and demo documentation. Local verification used the tests in this repository. Live deployment evidence is tracked above.
