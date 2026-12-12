# Manager pitch recording outline

Aim for 12–13 minutes. Prepare the GitHub Actions page for both deployments, the AKS port-forward, Cosmos Data Explorer and the Log Analytics workspace before recording. Run the controlled analytics batch in advance so its verified result is ready while you demonstrate a fresh order.

| Time | Show | Talking points |
| --- | --- | --- |
| 0:00–0:45 | Storefront | “This prototype lets customers order electronics, lets staff fulfill an order, and shows a manager which products generated fulfilled sales.” |
| 0:45–2:20 | README architecture diagram | Point to the two AKS components. Explain how Cosmos stores the order, Service Bus moves the work asynchronously, and Log Analytics turns fulfillment events into sales totals. |
| 2:20–5:30 | Storefront, employee desk, and Cosmos Data Explorer | Place one order and capture its ID. Show it become ready, request fulfillment, then check that the same ID is fulfilled. Open the corresponding Cosmos record. Optionally show the worker log with the same ID. |
| 5:30–7:45 | Log Analytics and the controlled batch | Run the KQL against the five validation IDs. Compare the two keyboard orders, one monitor and one pair of headphones against the expected CA$649.95. Show the second monitor order is ready and excluded. Explain grouping by ID before summation. |
| 7:45–10:15 | GitHub Actions and AKS | Use **Run workflow** on one component, show the run start, then open a completed deployment job to show Docker push, SHA-tagged image and rollout output. Show the current deployments with `kubectl -n bestbuy get deployments`. |
| 10:15–11:45 | README pricing table | “At 10,000 orders per month, the Belgium Central estimate is CA$249.42 before tax and credits. The always-on node is the largest line. One node and basic messaging are a reasonable fit for this prototype.” |
| 11:45–12:45 | Troubleshooting and conclusion | Explain how the SKU restriction and quota checks led to the Belgium Central choice. You can also show how duplicate delivery affects revenue reconciliation. Recap what the prototype demonstrates and one limitation, such as the single-node configuration. |

## Prepare your recording

Open the public repository README, the Azure Logs workspace, and the successful Actions runs before you start. In PowerShell, run:

```powershell
az aks get-credentials -g rg-cst8915-bestbuy -n aks-cst8915-bestbuy --admin
kubectl -n bestbuy get deployments
kubectl -n bestbuy port-forward svc/storefront 8080:80
```

Leave the port-forward open and load [the deployed storefront](http://localhost:8080). Sign in to the employee desk before you begin recording or pause while entering the key. Use the validation IDs already documented in the [README](README.md#validate-the-analytics) while the batch is inside the query's two-day lookback. For a later recording, generate a fresh batch with `python scripts/demo.py` and use the new IDs.

## What to say at the evidence screens

- **Order screen.** “I am placing one order and copying its tracking ID. The storefront saves it immediately. Service Bus delivers the command, and the worker moves the persisted status to ready. I can now fulfill it as an employee. The same order ID ends up fulfilled in Cosmos DB.”
- **Analytics screen.** “Azure Log Analytics returned four fulfilled orders, five units, and CA$649.95 across this five-order batch. Keyboards led at CA$269.97. I checked the same IDs in Cosmos DB. The extra monitor order was still ready and its CA$499.98 was excluded. The query groups events by order ID before adding the revenue.”
- **Pipeline screen.** Trigger the **Fulfillment worker** workflow on `main` while recording, then show its jobs. Use the [verified worker deployment](https://github.com/baryan456/CST8915-BestBuy-Final-Project/actions/runs/49033664394) or [verified storefront deployment](https://github.com/baryan456/CST8915-BestBuy-Final-Project/actions/runs/49033012029/attempts/3) to show the successful Docker push and AKS rollout while the new run finishes.
- **Troubleshooting.** “The first Storefront run pushed an image, then Azure refused its sign-in. The workflow log showed an immutable GitHub subject with owner and repository IDs. I matched the Azure credential to that exact subject and reran the deploy. Both components reached one ready replica.”

Upload the recording to YouTube, test the viewing link signed out if you use unlisted visibility, and replace the pending link in the README. Confirm your grader can open the public GitHub repository before submitting the link.
