"""Kestrel's orders server: read-only order tools over MCP.

Run it over stdio (an MCP client starts it as a subprocess):
    uv run python -m tooly.servers.orders
"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from tooly.data import load_seed

server = MCPServer(
    "kestrel-orders",
    instructions="Kestrel Outfitters' orders. Read-only: look orders up, never change them.",
)


def _orders() -> dict[str, dict]:
    return {o["order_id"]: o for o in load_seed()["orders"]}


def _describe(order: dict) -> str:
    items = ", ".join(order["items"])
    line = f"{order['order_id']}: {items}; total ${order['total']:.2f}; status {order['status']}"
    if order.get("delivered_on"):
        line += f" (delivered {order['delivered_on']})"
    return line


@server.tool()
def lookup_order(order_id: str) -> str:
    """Look up one Kestrel order by its id, for example K-1001. Returns items, total and status."""
    order = _orders().get(order_id.strip().upper())
    if order is None:
        raise ToolError(f"no order {order_id}; order ids look like K-1001")
    return _describe(order)


if __name__ == "__main__":
    server.run()
