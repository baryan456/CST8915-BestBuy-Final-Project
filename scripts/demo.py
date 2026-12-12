"""Run a deterministic batch against the deployed storefront through its port-forward."""

import argparse
import getpass
import json
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

CASES = [
    ("keyboard", 2, 17998, True),
    ("monitor", 1, 24999, True),
    ("headphones", 1, 12999, True),
    ("keyboard", 1, 8999, True),
    ("monitor", 2, 49998, False),
]


def call(base, path, data=None, employee_key=None):
    headers = {}
    if employee_key:
        headers["X-Employee-Key"] = employee_key
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = Request(base + path, data=None if data is None else json.dumps(data).encode(), headers=headers)
    try:
        with urlopen(request, timeout=10) as response:
            return json.load(response)
    except HTTPError as error:
        raise RuntimeError(f"{request.method} {path} returned HTTP {error.code}: {error.read().decode()}") from error


def wait_for(base, ids, status):
    expires = time.monotonic() + 90
    pending = set(ids)
    while pending and time.monotonic() < expires:
        observed = [call(base, "/api/orders/" + identifier) for identifier in pending]
        for order in observed:
            if order["status"] == status:
                print(f"{order['id']}  {status}")
                pending.remove(order["id"])
        if pending:
            time.sleep(2)
    if pending:
        raise RuntimeError(f"Timed out waiting for {status}: {', '.join(sorted(pending))}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8080")
    parser.add_argument("--output", type=Path, default=Path("demo-evidence.json"))
    args = parser.parse_args()
    base = args.base_url.rstrip("/")
    key = getpass.getpass("Employee access key: ")
    submitted = {}
    for sku, quantity, total, fulfill in CASES:
        identifier = str(uuid4())
        order = call(base, "/api/orders", {"id": identifier, "sku": sku, "quantity": quantity})
        if (order["status"], order["totalCents"]) != ("pending", total):
            raise RuntimeError(f"Unexpected response: {order}")
        print(f"{identifier}  pending  {sku} × {quantity}")
        submitted[identifier] = (sku, quantity, total, fulfill)

    wait_for(base, submitted, "ready")
    fulfilled_ids = [identifier for identifier, case in submitted.items() if case[3]]
    for identifier in fulfilled_ids:
        order = call(base, f"/api/employee/orders/{identifier}/fulfill", {}, key)
        if order["status"] != "fulfillment_requested":
            raise RuntimeError(f"Unexpected response: {order}")
        print(f"{identifier}  fulfillment_requested")
    wait_for(base, fulfilled_ids, "fulfilled")

    totals = {}
    for identifier, (sku, quantity, total, fulfill) in submitted.items():
        order = call(base, "/api/orders/" + identifier)
        expected_status = "fulfilled" if fulfill else "ready"
        if (order["status"], order["totalCents"]) != (expected_status, total):
            raise RuntimeError(f"Unexpected final response: {order}")
        if fulfill:
            row = totals.setdefault(sku, {"SKU": sku, "FulfilledOrders": 0, "UnitsSold": 0, "RevenueCents": 0})
            row["FulfilledOrders"] += 1
            row["UnitsSold"] += quantity
            row["RevenueCents"] += total
    expected = sorted(totals.values(), key=lambda row: (-row["RevenueCents"], row["SKU"]))
    result = {"orderIds": list(submitted), "unfulfilledId": next(i for i in submitted if i not in fulfilled_ids),
              "expected": expected}
    args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("Paste this line over ValidationOrderIds in analytics/fulfilled-sales.kql.")
    print("let ValidationOrderIds = dynamic(" + json.dumps(result["orderIds"]) + ");")
    print(json.dumps(expected, indent=2))
    print("Compare the Azure query output against", args.output)


if __name__ == "__main__":
    main()
