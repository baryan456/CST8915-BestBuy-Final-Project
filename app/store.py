import hmac
import os
from datetime import datetime, timezone
from uuid import UUID

from azure.core import MatchConditions
from azure.cosmos import CosmosClient
from azure.cosmos.exceptions import CosmosHttpResponseError, CosmosResourceNotFoundError
from flask import Flask, abort, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

CATALOG = {
    "keyboard": {"name": "Mechanical keyboard", "priceCents": 8999},
    "headphones": {"name": "Wireless headphones", "priceCents": 12999},
    "monitor": {"name": "27-inch monitor", "priceCents": 24999},
}
ORDER_FIELDS = ("id", "sku", "quantity", "unitPriceCents", "totalCents", "status", "createdAt", "fulfilledAt")


def public_order(order):
    return {key: order[key] for key in ORDER_FIELDS if key in order}


def order_id(value):
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        abort(400, "Enter a valid order ID.")


def create_app(orders=None, employee_key=None):
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 16 * 1024
    if orders is None:
        client = CosmosClient.from_connection_string(os.environ["COSMOS_CONNECTION_STRING"])
        orders = client.get_database_client(os.environ["COSMOS_DATABASE"]).get_container_client(os.environ["COSMOS_CONTAINER"])
    if employee_key is None:
        employee_key = os.environ["EMPLOYEE_KEY"]
    if not employee_key:
        raise ValueError("EMPLOYEE_KEY must have a value.")

    def require_employee():
        supplied = request.headers.get("X-Employee-Key", "")
        if not hmac.compare_digest(supplied.encode(), employee_key.encode()):
            abort(401, "Enter the employee access key.")

    def read_order(identifier):
        return orders.read_item(item=identifier, partition_key=identifier)

    @app.errorhandler(HTTPException)
    def api_error(error):
        return jsonify(error=error.description), error.code

    @app.errorhandler(CosmosResourceNotFoundError)
    def missing_order(error):
        return jsonify(error="Order or Cosmos DB container not found."), 404

    @app.errorhandler(CosmosHttpResponseError)
    def cosmos_error(error):
        app.logger.error("Cosmos DB request failed with status %s", error.status_code)
        return jsonify(error="Order storage is temporarily unavailable. Retry the request."), 503

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/ready")
    def ready():
        orders.read()
        return {"status": "ready"}

    @app.get("/")
    def home():
        return render_template("index.html", catalog=CATALOG)

    @app.get("/api/catalog")
    def catalog():
        return CATALOG

    @app.post("/api/orders")
    def place_order():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            abort(400, "Provide a JSON object.")
        identifier = order_id(data.get("id"))
        sku, quantity = data.get("sku"), data.get("quantity")
        if not isinstance(sku, str) or sku not in CATALOG:
            abort(400, "Select a product from the catalog.")
        if type(quantity) is not int or not 1 <= quantity <= 20:
            abort(400, "Quantity must be a whole number from 1 to 20.")
        price = CATALOG[sku]["priceCents"]
        item = {
            "id": identifier,
            "sku": sku,
            "quantity": quantity,
            "unitPriceCents": price,
            "totalCents": price * quantity,
            "status": "pending",
            "createdAt": datetime.now(timezone.utc).isoformat(),
        }
        try:
            saved = orders.create_item(body=item)
        except CosmosHttpResponseError as error:
            if error.status_code != 409:
                raise
            saved = read_order(identifier)
            if (saved["sku"], saved["quantity"]) != (sku, quantity):
                abort(409, "This order ID already belongs to a different request.")
            return public_order(saved), 200
        return public_order(saved), 201

    @app.get("/api/orders/<identifier>")
    def get_order(identifier):
        return public_order(read_order(order_id(identifier)))

    @app.get("/api/employee/orders")
    def employee_orders():
        require_employee()
        items = orders.query_items(
            query="SELECT TOP 50 * FROM c WHERE c.status IN ('ready', 'fulfillment_requested') ORDER BY c.createdAt DESC",
            enable_cross_partition_query=True,
        )
        return jsonify([public_order(item) for item in items])

    @app.post("/api/employee/orders/<identifier>/fulfill")
    def request_fulfillment(identifier):
        require_employee()
        identifier = order_id(identifier)
        for attempt in range(3):
            item = read_order(identifier)
            if item["status"] in ("fulfilled", "fulfillment_requested"):
                return public_order(item), 200
            if item["status"] != "ready":
                abort(409, "Wait until the order is ready for fulfillment.")
            item["status"] = "fulfillment_requested"
            try:
                updated = orders.replace_item(
                    item=identifier, body=item, etag=item["_etag"],
                    match_condition=MatchConditions.IfNotModified,
                )
                return public_order(updated), 202
            except CosmosHttpResponseError as error:
                if error.status_code != 412:
                    raise
        abort(409, "The order changed. Refresh and retry.")

    return app
