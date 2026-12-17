"""Kestrel's stock: what's on the shelves. Read-only, and nobody's private data.

It has a tool called `search`, like the tickets server: two teams wrote two servers and
both chose the obvious name. Chapter 11's gateway keeps them apart.

Run it over stdio:
    uv run python -m tooly.servers.inventory
"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from tooly.auth.verifier import AuthConfig, server_auth_kwargs
from tooly.data import stock


def _line(item: dict) -> str:
    return f"{item['sku']}: {item['name']}, ${item['price']:.2f}, {item['in_stock']} in stock"


def build(auth: AuthConfig | None = None) -> MCPServer:
    srv = MCPServer("kestrel-inventory", instructions="Kestrel's stock levels and prices.",
                    **server_auth_kwargs(auth))

    @srv.tool()
    def search(text: str) -> str:
        """Search stock items by name or SKU, for example "tent" or "TEN-RDG2". Case doesn't matter."""
        wanted = text.strip().lower()
        rows = [i for i in stock() if wanted in i["name"].lower() or wanted in i["sku"].lower()]
        return "\n".join(_line(i) for i in rows) if rows else f"no stock items match {text!r}"

    @srv.tool()
    def stock_level(sku: str) -> str:
        """How many of one item are in stock, by SKU, for example TEN-RDG2."""
        wanted = sku.strip().upper()
        for item in stock():
            if item["sku"] == wanted:
                return _line(item)
        raise ToolError(f"no item {wanted}; SKUs look like TEN-RDG2")

    return srv


server = build()

if __name__ == "__main__":
    server.run()
