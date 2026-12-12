import json
import logging
import os
import signal
import time
from datetime import datetime, timezone
from pathlib import Path
from threading import Event
from uuid import UUID

from azure.core import MatchConditions
from azure.cosmos import CosmosClient
from azure.cosmos.exceptions import CosmosHttpResponseError, CosmosResourceNotFoundError
from azure.servicebus import ServiceBusClient, ServiceBusMessage
from azure.servicebus.exceptions import ServiceBusError

TRANSITIONS = {"pending": "ready", "fulfillment_requested": "fulfilled"}
LOG = logging.getLogger(__name__)
HEARTBEAT = Path('/tmp/bestbuy-worker-heartbeat')


def dispatch(orders, sender):
    items = orders.query_items(
        query="SELECT TOP 100 c.id, c.status FROM c WHERE c.status IN ('pending', 'fulfillment_requested') ORDER BY c.createdAt",
        enable_cross_partition_query=True,
    )
    for item in items:
        command = {"id": item["id"], "expected": item["status"]}
        sender.send_messages(ServiceBusMessage(
            json.dumps(command),
            message_id=f"{item['id']}:{item['status']}",
            content_type="application/json",
        ))


def transition(orders, identifier, expected):
    item = orders.read_item(item=identifier, partition_key=identifier)
    if item["status"] != expected:
        return item
    item["status"] = TRANSITIONS[expected]
    if item["status"] == "fulfilled":
        item["fulfilledAt"] = datetime.now(timezone.utc).isoformat()
    return orders.replace_item(
        item=identifier, body=item, etag=item["_etag"],
        match_condition=MatchConditions.IfNotModified,
    )


def emit_fulfillment(item):
    print(json.dumps({
        "event": "order_fulfilled",
        "orderId": item["id"],
        "sku": item["sku"],
        "quantity": item["quantity"],
        "totalCents": item["totalCents"],
        "fulfilledAt": item["fulfilledAt"],
    }), flush=True)


def process(orders, receiver, message):
    try:
        command = json.loads(b"".join(message.body))
        identifier = str(UUID(command["id"]))
        expected = command["expected"]
        if expected not in TRANSITIONS:
            raise ValueError("Unknown order transition")
    except (KeyError, ValueError, TypeError, AttributeError):
        receiver.dead_letter_message(message, reason="InvalidOrderCommand")
        return

    try:
        item = transition(orders, identifier, expected)
    except CosmosResourceNotFoundError:
        receiver.dead_letter_message(message, reason="OrderNotFound")
        return
    except CosmosHttpResponseError as error:
        if error.status_code != 412:
            raise
        receiver.abandon_message(message)
        return

    # Emit before settlement so a Cosmos commit followed by a restart can still be logged.
    if expected == "fulfillment_requested" and item["status"] == "fulfilled":
        emit_fulfillment(item)
    receiver.complete_message(message)


def main():
    logging.basicConfig(level=logging.WARNING)
    stopped = Event()
    signal.signal(signal.SIGTERM, lambda *_: stopped.set())
    signal.signal(signal.SIGINT, lambda *_: stopped.set())
    cosmos = CosmosClient.from_connection_string(os.environ["COSMOS_CONNECTION_STRING"])
    orders = cosmos.get_database_client(os.environ["COSMOS_DATABASE"]).get_container_client(os.environ["COSMOS_CONTAINER"])
    connection = os.environ["SERVICE_BUS_CONNECTION_STRING"]
    queue = os.environ["SERVICE_BUS_QUEUE"]
    poll_seconds = int(os.getenv("OUTBOX_POLL_SECONDS", "10"))
    backoff = 2
    while not stopped.is_set():
        try:
            with ServiceBusClient.from_connection_string(connection) as bus:
                with bus.get_queue_sender(queue_name=queue) as sender, bus.get_queue_receiver(queue_name=queue) as receiver:
                    next_dispatch = 0
                    while not stopped.is_set():
                        if time.monotonic() >= next_dispatch:
                            dispatch(orders, sender)
                            next_dispatch = time.monotonic() + poll_seconds
                        for message in receiver.receive_messages(max_message_count=1, max_wait_time=2):
                            process(orders, receiver, message)
                        HEARTBEAT.touch()
                        backoff = 2
        except (ServiceBusError, CosmosHttpResponseError) as error:
            LOG.warning("Fulfillment dependency returned %s. Retrying in %s seconds.", type(error).__name__, backoff)
            stopped.wait(backoff)
            backoff = min(backoff * 2, 30)


if __name__ == "__main__":
    main()
