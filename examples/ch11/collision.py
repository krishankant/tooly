"""Chapter 11: two servers, one tool name. What a client sees directly, then through the gateway.

Needs the same terminals as team_views.py.
    uv run python examples/ch11/collision.py
"""

import time

import anyio
import httpx
from mcp import Client

from tooly.agent.mcp_tools import http_client_params
from tooly.auth.login import obtain_token

AUTH = "http://127.0.0.1:8000"
GATEWAY = "http://127.0.0.1:8010/mcp"
DIRECT = {"tickets": "http://127.0.0.1:8003/mcp", "inventory": "http://127.0.0.1:8004/mcp"}
CALLS = 20


async def main() -> None:
    print("--- connected straight to two servers")
    for server, url in DIRECT.items():
        async with Client(url) as client:
            for tool in (await client.list_tools()).tools:
                if tool.name == "search":
                    print(f"{server:9} offers {tool.name!r}: {tool.description}")

    with httpx.Client() as http:
        token = obtain_token(http, AUTH, "sam", GATEWAY, "orders:read orders:read:all orders:refund tickets:read")
    print("--- through the gateway")
    async with Client(http_client_params(GATEWAY, token)) as client:
        for tool in (await client.list_tools()).tools:
            if tool.name.endswith(".search"):
                print(f"gateway offers {tool.name!r}: {tool.description}")

        print(f"--- the cost of the extra hop: {CALLS} calls of inventory.stock_level each way")
        start = time.perf_counter()
        for _ in range(CALLS):
            await client.call_tool("inventory.stock_level", {"sku": "TEN-RDG2"})
        through = time.perf_counter() - start
    async with Client(DIRECT["inventory"]) as client:
        start = time.perf_counter()
        for _ in range(CALLS):
            await client.call_tool("stock_level", {"sku": "TEN-RDG2"})
        direct = time.perf_counter() - start
    print(f"direct:  {direct:.3f} s, {direct / CALLS * 1000:.1f} ms per call")
    print(f"gateway: {through:.3f} s, {through / CALLS * 1000:.1f} ms per call")


anyio.run(main)
