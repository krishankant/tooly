"""Chapter 08: the same three calls as three different people.

Start, each in its own terminal:
    uv run tooly auth-server
    uv run tooly serve orders --port 8001 --auth http://127.0.0.1:8000
Then:
    uv run python examples/ch08/whose_order.py
"""

import anyio
import httpx
from mcp import Client

from tooly.agent.mcp_tools import http_client_params
from tooly.auth.login import obtain_token

AUTH = "http://127.0.0.1:8000"
ORDERS = "http://127.0.0.1:8001/mcp"
CALLS = [("lookup_order", {"order_id": "K-1001"}),   # Ana's order
         ("lookup_order", {"order_id": "K-1002"}),   # Ben's order
         ("list_orders", {"email": "ben.okafor@mail.example"})]


async def main() -> None:
    with httpx.Client() as http:
        tokens = {"ana": obtain_token(http, AUTH, "ana", ORDERS, "orders:read"),
                  "ben": obtain_token(http, AUTH, "ben", ORDERS, "orders:read"),
                  "sam": obtain_token(http, AUTH, "sam", ORDERS, "orders:read orders:read:all")}
    for user, token in tokens.items():
        print(f"--- {user}")
        async with Client(http_client_params(ORDERS, token)) as client:
            for name, args in CALLS:
                result = await client.call_tool(name, args)
                flag = "ERROR " if result.is_error else ""
                first = result.content[0].text.splitlines()[0]
                print(f"{name}({list(args.values())[0]}) -> {flag}{first}")


anyio.run(main)
