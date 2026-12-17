"""App 1: the support chat bot. Someone wrote its own order lookup tool."""

from tooly.data import load_seed


def lookup_order(order_id: str) -> str:
    """Look up a customer order by id (like K-1001). Returns the status and delivery date."""
    for order in load_seed()["orders"]:
        if order["order_id"] == order_id.strip().upper():
            return f"{order['order_id']} is {order['status']}, delivered {order.get('delivered_on', 'not yet')}"
    return f"No order {order_id}. Order ids look like K-1001."
