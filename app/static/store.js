const orderId = document.querySelector("#order-id");
const purchaseResult = document.querySelector("#purchase-result");
const trackResult = document.querySelector("#track-result");
const employeeResult = document.querySelector("#employee-result");
const employeeOrders = document.querySelector("#employee-orders");
const employeeKey = document.querySelector("#employee-key");

const statuses = {
  pending: "Order received",
  ready: "Ready for fulfillment",
  fulfillment_requested: "Fulfillment requested",
  fulfilled: "Fulfilled",
};

async function api(path, options) {
  const response = await fetch(path, options);
  const body = await response.json();
  if (!response.ok) throw new Error(body.error || "The request failed.");
  return body;
}

for (const form of document.querySelectorAll(".order-form")) {
  let pendingOrder;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const quantity = Number(form.elements.quantity.value);
    if (!pendingOrder || pendingOrder.quantity !== quantity) {
      pendingOrder = { id: crypto.randomUUID(), sku: form.dataset.sku, quantity };
    }
    const button = form.querySelector("button");
    button.disabled = true;
    purchaseResult.textContent = "Placing order…";
    try {
      const order = await api("/api/orders", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(pendingOrder),
      });
      orderId.value = order.id;
      purchaseResult.textContent = "Order placed. Order ID " + order.id;
      trackResult.textContent = statuses[order.status];
      pendingOrder = undefined;
    } catch (error) {
      purchaseResult.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
}

document.querySelector("#track-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    const order = await api("/api/orders/" + encodeURIComponent(orderId.value.trim()));
    trackResult.textContent = statuses[order.status];
  } catch (error) {
    trackResult.textContent = error.message;
  }
});

employeeKey.addEventListener("input", () => {
  employeeOrders.replaceChildren();
  employeeResult.textContent = "";
});

async function loadEmployeeOrders() {
  const key = employeeKey.value;
  employeeOrders.replaceChildren();
  const orders = await api("/api/employee/orders", { headers: { "X-Employee-Key": key } });
  if (employeeKey.value !== key) return;
  employeeResult.textContent = orders.length ? "" : "There are no orders waiting for fulfillment.";
  for (const order of orders) {
    const row = document.createElement("li");
    row.textContent = order.id + " · " + order.sku + " × " + order.quantity + " · " + statuses[order.status] + " ";
    if (order.status === "ready") {
      const button = document.createElement("button");
      button.textContent = "Fulfill";
      button.setAttribute("aria-label", "Fulfill " + order.sku + " order " + order.id);
      button.addEventListener("click", async () => {
        button.disabled = true;
        try {
          await api("/api/employee/orders/" + order.id + "/fulfill", {
            method: "POST",
            headers: { "X-Employee-Key": key },
          });
          await loadEmployeeOrders();
          employeeResult.textContent = "Fulfillment requested for " + order.id + ".";
        } catch (error) {
          employeeResult.textContent = error.message;
          button.disabled = false;
        }
      });
      row.append(button);
    }
    employeeOrders.append(row);
  }
}

document.querySelector("#employee-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await loadEmployeeOrders();
  } catch (error) {
    employeeResult.textContent = error.message;
  }
});
