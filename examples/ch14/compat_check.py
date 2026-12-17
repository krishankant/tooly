"""Chapter 14: is a new release of the stock server safe for the clients already using it?

Version 1 is kestrel-stock-mcp as published. Version 2 adds an optional `limit` to search
(compatible). Version 3 renames `text` to `query` and adds a required `warehouse` (breaking).

    uv run python examples/ch14/compat_check.py
"""

import sys
from pathlib import Path

import anyio
from mcp import Client
from mcp.server.mcpserver import MCPServer

sys.path.insert(0, str(Path(__file__).parents[2] / "packages" / "kestrel-stock-mcp" / "src"))
import kestrel_stock_mcp  # noqa: E402

from tooly.compat import compare  # noqa: E402


def v2() -> MCPServer:
    srv = MCPServer("kestrel-stock")

    @srv.tool()
    def search(text: str, limit: int = 20) -> str:
        """Search stock items by name or SKU, for example "tent" or "TEN-RDG2". Case doesn't matter."""
        return ""

    @srv.tool()
    def stock_level(sku: str) -> str:
        """How many of one item are in stock, by SKU, for example TEN-RDG2."""
        return ""

    return srv


def v3() -> MCPServer:
    srv = MCPServer("kestrel-stock")

    @srv.tool()
    def search(query: str, warehouse: str) -> str:
        """Search one warehouse's stock by name or SKU."""
        return ""

    return srv


async def tools(server) -> list[dict]:
    async with Client(server) as client:
        return [t.model_dump(mode="json", by_alias=True, exclude_none=True) for t in (await client.list_tools()).tools]


async def main() -> None:
    v1 = await tools(kestrel_stock_mcp.build())
    for label, server in (("v1 -> v2", v2()), ("v1 -> v3", v3())):
        changes = compare(v1, await tools(server))
        print(f"--- {label}")
        for c in changes:
            print(f"{'BREAKING' if c.breaking else 'ok      '} {c.tool}: {c.kind}: {c.detail}")
        print(f"{sum(c.breaking for c in changes)} breaking")


anyio.run(main)
