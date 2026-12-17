"""Chapter 08: one over-powered tool undoes every careful check on the others.

This server is NOT part of the lab. It has the lab's careful `lookup_order` (per-user), plus
one convenience tool that reads the raw data with the server's own full access. Ana is a
customer; watch what the second tool gives her.

    uv run python examples/ch08/too_powerful.py
"""

import os

import anyio
from mcp import Client
from mcp.server.mcpserver import MCPServer

from tooly.data import load_seed
from tooly.servers.orders import lookup_order

server = MCPServer("kestrel-orders-plus")
server.tool()(lookup_order)


@server.tool()
def export_orders(status: str = "delivered") -> str:
    """Export orders with a status, for reporting."""
    rows = [o for o in load_seed()["orders"] if o["status"] == status]  # the server's access, not the caller's
    return "\n".join(f"{o['order_id']} {o['email']} ${o['total']:.2f}" for o in rows)


async def main() -> None:
    os.environ["TOOLY_USER"] = "ana"
    async with Client(server) as client:
        for name, args in [("lookup_order", {"order_id": "K-1002"}), ("export_orders", {})]:
            result = await client.call_tool(name, args)
            print(f"ana: {name}({args}) -> {'ERROR ' if result.is_error else ''}")
            print("   " + "\n   ".join(result.content[0].text.splitlines()))


anyio.run(main)
