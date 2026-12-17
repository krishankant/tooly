"""kestrel-stock-mcp: Kestrel's public stock levels and prices, as an MCP server.

Self-contained on purpose: it depends only on the MCP SDK and carries its own data, so anyone
can install and run it without the rest of the course.
"""

from __future__ import annotations

import argparse
import json
from importlib import resources

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

__version__ = "1.0.0"


def stock() -> list[dict]:
    return json.loads(resources.files(__package__).joinpath("data.json").read_text())


def _line(item: dict) -> str:
    return f"{item['sku']}: {item['name']}, ${item['price']:.2f}, {item['in_stock']} in stock"


def build(**server_options) -> MCPServer:
    """The server. `server_options` go to MCPServer, for example to require tokens."""
    srv = MCPServer("kestrel-stock", version=__version__, instructions="Kestrel's stock levels and prices.",
                    **server_options)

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


def main() -> None:
    parser = argparse.ArgumentParser(prog="kestrel-stock-mcp", description=__doc__.splitlines()[0])
    parser.add_argument("--http", type=int, metavar="PORT", help="serve over HTTP on 127.0.0.1:PORT, not stdio")
    args = parser.parse_args()
    if args.http:
        build().run("streamable-http", host="127.0.0.1", port=args.http)
    else:
        build().run()
