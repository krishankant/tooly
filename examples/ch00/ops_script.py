"""App 2: the warehouse team's agent script. Someone else copied the tool a month later and changed it."""

from tooly.data import load_seed


def lookup_order(order_id: str) -> str:
    """Get order."""
    orders = {o["order_id"]: o for o in load_seed()["orders"]}
    return str(orders[order_id])  # an unknown id raises KeyError; a lowercase id isn't found either
