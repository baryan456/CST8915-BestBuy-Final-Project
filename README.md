# Best Buy Cloud Store

CST8915 final project · Aryan Banoth

This prototype follows an electronics order from checkout to fulfillment. Customers get a tracking ID, employees fulfill orders at the employee desk, and managers can see which products brought in the most revenue from fulfilled orders.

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

1. When a customer places an order, the storefront saves it in Cosmos DB as `pending` and returns a tracking ID. It calculates prices on the server in cents. Retrying the same ID with the same cart returns the existing order.
2. The worker finds pending work, sends a command to Service Bus, and processes it with PeekLock. The order moves to `ready`. If the broker is temporarily unavailable, the saved status lets the worker pick up the work again.
3. When an employee selects **Fulfill**, the storefront records `fulfillment_requested`. The worker handles a second command, saves `fulfilled` and its UTC timestamp, and logs the event before acknowledging the message. Cosmos DB ETags protect concurrent updates.
4. Container Insights sends the events to Azure Log Analytics. The sales query counts each order ID once. If the logs are delayed, the Cosmos DB records can be used to check the report.

## Azure service choices and trade-offs

| Azure service | Why I chose it |
| --- | --- |
| AKS Free cluster management | One Linux node runs both components and keeps the demo affordable. For production, I would use more nodes and consider a control-plane tier with an uptime SLA. |
| Azure Service Bus Basic | The managed queue separates order placement from fulfillment. PeekLock lets the worker acknowledge a command after processing it. Standard would be useful if the store needed topics or broker-side duplicate detection. |
| Azure Cosmos DB for NoSQL Serverless | I can look up orders by ID and use ETags to protect updates. Serverless suits uneven demo traffic, although the worker still spends request units checking for work when the store is quiet. |
| Azure Monitor Container Insights and Log Analytics | The same service collects worker logs and runs the sales query in KQL. I would consider a dedicated streaming pipeline if the business needed lower reporting latency. |
| Managed disk and networking | The managed disk holds the node's operating system. A Standard Load Balancer and one public IP handle outbound traffic. The demo uses a local port-forward. A public store would need HTTPS ingress and individual employee accounts. |
| Microsoft Entra ID and managed identity | GitHub Actions uses OpenID Connect to deploy into the project namespace. The app gets connection strings from Kubernetes Secrets. Workload Identity and data-plane roles could replace those strings. |

## Estimated monthly cost at 10,000 orders

I estimate **CA$249.42 per month** in **Belgium Central** at **10,000 placed and fulfilled orders**, before taxes and student credits. I used Canadian dollar retail rates retrieved on December 12, 2026. [Azure Retail Prices API](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices)

The estimate assumes 730 hours for one Linux node, 1 GB of average Cosmos DB storage including indexes, 5 million request units, one outbound load balancer rule, 10 GB of processed traffic, and 6 GB of log ingestion. The first 5 GB of Analytics Logs is covered by the monthly allowance. If the billing account has already used that allowance, the estimate rises to **CA$270.83**.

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

The VM is the largest expense at **CA$202.72 per month**. The broker budget includes two commands per order, along with settlement, retries, and idle receive requests. The Cosmos DB estimate covers about 263,000 dispatch checks per month plus application reads, writes, and readiness checks. The 10,000 orders are the pricing scenario. GitHub and Docker Hub sit outside the Azure estimate.

## Deployment

Run the setup scripts in Git Bash on Windows or Azure Cloud Shell. You need Azure CLI, kubectl, an Azure subscription that can create the resources, and permission to assign AKS roles. Run the demo port-forward from the computer where you'll open the storefront.

### 1. Provision and configure Azure

Run these commands from the repository root. In Git Bash on Windows, first run `export MSYS2_ARG_CONV_EXCL='/subscriptions/;/id'` to preserve Azure resource IDs and the Cosmos DB partition key.

```bash
az account show -o table
export STUDENT_SUFFIX=aryan4831  # Change if either global name is taken.
export GITHUB_OIDC_SUBJECT='repo:baryan456@329761340/CST8915-BestBuy-Final-Project@1494318572:ref:refs/heads/main'
bash scripts/provision.sh
bash scripts/bootstrap.sh
bash scripts/configure-oidc.sh
```

The scripts create one Linux `Standard_D4als_v6` node in Belgium Central. The default resource group is `rg-cst8915-bestbuy` and the cluster is `aks-cst8915-bestbuy`. Setup also creates the Service Bus queue, the serverless Cosmos DB container partitioned on `/id`, and the Log Analytics workspace. The bootstrap script sets up the [namespace and ConfigMap](Deployment%20Files/config.yaml), creates the two Kubernetes Secrets, and asks for the employee key you will use in the demo.

### 2. Enable CI/CD

Create the two public Docker Hub repositories listed below. Add a Docker Hub token with write permission to GitHub Actions as `DOCKERHUB_TOKEN`. Add the following repository variables under **Settings → Secrets and variables → Actions → Variables**.

| Repository variable | Value |
| --- | --- |
| `DOCKERHUB_USERNAME` | Your Docker Hub username, `baryan456` for this deployment |
| `AZURE_CLIENT_ID` | Printed by `scripts/configure-oidc.sh` |
| `AZURE_TENANT_ID` | Printed by `scripts/configure-oidc.sh` |
| `AZURE_SUBSCRIPTION_ID` | Printed by `scripts/configure-oidc.sh` |
| `AZURE_RESOURCE_GROUP` | `rg-cst8915-bestbuy` or your chosen group |
| `AZURE_CLUSTER` | `aks-cst8915-bestbuy` or your chosen cluster |
| `DEPLOY_ENABLED` | `true` after the AKS bootstrap and GitHub settings are ready |

In GitHub **Actions**, run **Storefront** and **Fulfillment worker** on `main`. Each workflow tests the code, publishes a Docker image tagged with the commit SHA, and checks the AKS rollout. The runs below both finished with one ready replica.

| Component | Source | Docker Hub image | Successful build-and-deploy run |
| --- | --- | --- | --- |
| Storefront | [app/](app/) | [baryan456/bestbuy-storefront @ 28555ae](https://hub.docker.com/r/baryan456/bestbuy-storefront/tags?name=28555ae327cd196aba1cf294c415a92f0836600e) | [Storefront deployment, attempt 3](https://github.com/baryan456/CST8915-BestBuy-Final-Project/actions/runs/49033012029/attempts/3) |
| Fulfillment worker | [worker/](worker/) | [baryan456/bestbuy-fulfillment-worker @ 28555ae](https://hub.docker.com/r/baryan456/bestbuy-fulfillment-worker/tags?name=28555ae327cd196aba1cf294c415a92f0836600e) | [Fulfillment worker deployment](https://github.com/baryan456/CST8915-BestBuy-Final-Project/actions/runs/49033664394) |

### 3. Open the deployed storefront

Run these commands in your local terminal and leave the port-forward running.

```bash
az aks get-credentials -g rg-cst8915-bestbuy -n aks-cst8915-bestbuy --admin
kubectl -n bestbuy get deployments,pods,services
kubectl -n bestbuy port-forward svc/storefront 8080:80
```

Open the [storefront](http://localhost:8080), place an order, and copy its tracking ID. When it shows **Ready for fulfillment**, open the employee desk and fulfill it. Check that the same order now shows **Fulfilled**, then look it up in Cosmos DB Data Explorer under **BestBuy → Orders → Items**. If a rollout replaces the storefront pod, restart the port-forward.

## Validate the analytics

**Which products brought in the most revenue from fulfilled orders?** The [sales query](analytics/fulfilled-sales.kql) reads the worker's events in Azure Log Analytics and counts each order ID once. Leave `ValidationOrderIds` empty to see the last 24 hours of sales.

### Live sales view

These are the live figures captured for the demo. The totals change as orders are fulfilled and older orders drop out of the 24-hour window.

| Product | Fulfilled orders | Units sold | Revenue |
| --- | ---: | ---: | ---: |
| Monitor | 2 | 3 | CA$749.97 |
| Keyboard | 3 | 4 | CA$359.96 |
| Headphones | 2 | 2 | CA$259.98 |
| **Total** | **7** | **9** | **CA$1,369.91** |

Monitors brought in the most revenue. Keyboards sold the most units.

### Controlled test checked against Cosmos DB

For a result I could verify, I placed five orders and fulfilled four. I ran the query for those five IDs and compared the totals with the matching Cosmos DB records. At the **December 12, 2026, 22:30 UTC** cutoff, the second monitor order was still `ready`. Its **CA$499.98** was left out of the snapshot. It was fulfilled later and appears in the live sales view.

| Product | Fulfilled orders | Units sold | Revenue |
| --- | ---: | ---: | ---: |
| Keyboard | 2 | 3 | CA$269.97 |
| Monitor | 1 | 1 | CA$249.99 |
| Headphones | 1 | 1 | CA$129.99 |
| **Total** | **4** | **5** | **CA$649.95** |

To reproduce the snapshot while the events are still retained, replace the empty ID list in [the sales query](analytics/fulfilled-sales.kql) with these IDs.

```kusto
let ValidationOrderIds = dynamic(["0c0d56a6-19ac-48eb-b7be-5cd74636ead2","979f621f-e435-40c0-9905-901cdaf90543","09498367-c03e-40c9-b914-24e11aad2d24","e389df50-dd24-4bef-a521-d9cfbddc2b0d","f0582fc8-b736-4ef1-bf89-2a159f745429"]);
```

Add this cutoff immediately before the first `summarize`. If the batch is older than the query's two-day window, replace the relative `TimeGenerated` filter with a date range covering December 12, 2026, and select **Set in query** in the portal time picker.

```kusto
| where FulfilledAt < datetime(2026-12-12T22:30:00Z)
```

To generate a fresh batch, leave the port-forward running and use a separate terminal.

```bash
python scripts/demo.py
kubectl -n bestbuy logs deployment/fulfillment-worker --tail=30
```

The script writes the new order IDs and expected totals to `demo-evidence.json`. Add those IDs to the sales query and leave the fifth order ready while you compare the results. Three local tests also passed, covering employee authorization, repeated order placement, duplicate broker delivery, and malformed commands.

## Troubleshooting

**GitHub Actions could push the image, but Azure sign-in failed.** The first Storefront deploy stopped at `AADSTS700213`. I compared the subject in the workflow log with the Azure credential and found that GitHub included the owner and repository IDs. I updated the credential to match the `main` branch's exact subject and reran the deployment. Both components reached one ready replica.

**The original VM was unavailable in Canada Central.** Azure reported `NotAvailableForSubscription` for `Standard_D2s_v5`, and that VM family had zero quota. I checked Belgium Central and confirmed that AKS was available and that both the region and the Dalv6 family had 10 vCPUs of quota. I switched to a four-vCPU `Standard_D4als_v6` and updated the estimate.

**A queue command can arrive twice.** I replayed a fulfillment command in a local test and checked that the original Cosmos DB timestamp stayed the same. Both logs carried the same order ID and amount, so the KQL groups events by order ID before summing revenue.

If an order stays `pending`, start with `kubectl -n bestbuy logs deployment/fulfillment-worker` and check the active and dead-letter message counts. If the order is fulfilled but the sales query returns nothing, compare the worker log with the events that have arrived in Log Analytics.

## Manager pitch

[Watch the manager pitch on YouTube](https://youtu.be/cBqLeq3Tlnk). The [recording guide](PITCH.md) covers the live order, sales validation, deployment workflow, and cost discussion. The pitch has a 15-minute limit.

## Starter code and AI disclosure

This project uses an original Flask storefront and Python fulfillment worker. I used no Pet Store source files. [Course assignment](https://github.com/ramymohamed10/26F_Final_Project_Assignment)

I provisioned the Azure resources, configured Kubernetes and the Azure deployment identity,write the deployment scripts, workflows, tests, KQL, cost estimate, set up the Docker Hub repositories and GitHub Actions settings, and recorded the manager pitch. I also reviewed the stored orders and sales results in the Azure portal.

I used [OpenAI ChatGPT](https://chatgpt.com/) to help design and implement the app,  and documentation structure, and troubleshoot and verify the live deployment.
