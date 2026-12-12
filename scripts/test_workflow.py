import contextlib
import copy
import io
import json
import unittest
from types import SimpleNamespace
from uuid import uuid4

from azure.cosmos.exceptions import CosmosHttpResponseError

from app.store import create_app
from worker.fulfillment import dispatch, process


class DemoOrders:
    def __init__(self):
        self.items = {}

    def create_item(self, body):
        if body["id"] in self.items:
            raise CosmosHttpResponseError(status_code=409)
        self.items[body["id"]] = {**body, "_etag": "1"}
        return copy.deepcopy(self.items[body["id"]])

    def read_item(self, item, partition_key):
        assert item == partition_key
        return copy.deepcopy(self.items[item])

    def replace_item(self, item, body, etag, match_condition):
        if self.items[item]["_etag"] != etag:
            raise CosmosHttpResponseError(status_code=412)
        self.items[item] = {**body, "_etag": str(int(etag) + 1)}
        return copy.deepcopy(self.items[item])

    def query_items(self, query, **kwargs):
        statuses = ("ready", "fulfillment_requested") if "TOP 50" in query else ("pending", "fulfillment_requested")
        return [copy.deepcopy(item) for item in self.items.values() if item["status"] in statuses]


class RetailWorkflowTest(unittest.TestCase):
    def setUp(self):
        self.orders = DemoOrders()
        self.client = create_app(self.orders, "demo-key").test_client()
        self.identifier = str(uuid4())
        self.order_url = "/api/orders/" + self.identifier
        self.fulfill_url = "/api/employee/orders/" + self.identifier + "/fulfill"
        self.employee = {"X-Employee-Key": "demo-key"}
        self.messages = []
        self.sender = SimpleNamespace(send_messages=self.messages.append)
        self.settled = []
        self.receiver = SimpleNamespace(complete_message=self.settled.append)

    def test_retail_lifecycle_and_analytics_retry(self):
        self.assertIn(b"Shop electronics", self.client.get("/").data)
        request = {"id": self.identifier, "sku": "keyboard", "quantity": 2}
        self.assertEqual(self.client.post("/api/orders", json=request).status_code, 201)
        self.assertEqual(self.client.post("/api/orders", json=request).status_code, 200)
        self.assertEqual(self.client.post("/api/orders", json={**request, "quantity": 3}).status_code, 409)
        self.assertEqual(self.client.post(self.fulfill_url).status_code, 401)
        self.assertEqual(self.client.post(self.fulfill_url, headers=self.employee).status_code, 409)

        dispatch(self.orders, self.sender)
        self.assertEqual(len(self.messages), 1)
        process(self.orders, self.receiver, self.messages.pop())
        queue = self.client.get("/api/employee/orders", headers=self.employee).json
        self.assertEqual([item["id"] for item in queue], [self.identifier])
        self.assertEqual(self.client.post(self.fulfill_url, headers=self.employee).status_code, 202)
        self.assertEqual(self.client.post(self.fulfill_url, headers=self.employee).status_code, 200)

        dispatch(self.orders, self.sender)
        self.assertEqual(len(self.messages), 1)
        command = self.messages.pop()
        logged = io.StringIO()
        with contextlib.redirect_stdout(logged):
            process(self.orders, self.receiver, command)
            process(self.orders, self.receiver, command)

        order = self.client.get(self.order_url).json
        self.assertEqual(order["status"], "fulfilled")
        self.assertEqual(order["totalCents"], 17998)
        events = [json.loads(line) for line in logged.getvalue().splitlines()]
        self.assertEqual(events[0], events[1])
        self.assertEqual(events[0]["fulfilledAt"], order["fulfilledAt"])
        self.assertEqual(events[0]["orderId"], self.identifier)
        self.assertEqual(events[0]["totalCents"], order["totalCents"])
        self.assertEqual(len(self.settled), 3)

    def test_invalid_body(self):
        for payload in ([], {"id": self.identifier, "sku": [], "quantity": 1},
                        {"id": self.identifier, "sku": "keyboard", "quantity": True}):
            with self.subTest(payload=payload):
                self.assertEqual(self.client.post("/api/orders", json=payload).status_code, 400)

    def test_invalid_broker_command_is_dead_lettered(self):
        rejected = []
        receiver = SimpleNamespace(dead_letter_message=lambda message, reason: rejected.append(reason))
        process(self.orders, receiver, SimpleNamespace(body=[b'{"id":"invalid","expected":"pending"}']))
        self.assertEqual(rejected, ["InvalidOrderCommand"])


if __name__ == "__main__":
    unittest.main()
