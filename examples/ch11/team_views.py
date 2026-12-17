"""Chapter 11: one gateway, two teams, two different views of the same servers.

Start, each in its own terminal (the upstreams without --auth: chapter 12 changes that):
    uv run tooly auth-server
    uv run tooly serve orders --port 8001
    uv run tooly serve docs --port 8002
    uv run tooly serve tickets --port 8003
    uv run tooly serve inventory --port 8004
    uv run tooly gateway serve --auth http://127.0.0.1:8000
Then:
    uv run python examples/ch11/team_views.py
"""

import anyio
import httpx
from mcp import Client

from tooly.agent.mcp_tools import http_client_params
from tooly.auth.login import obtain_token

AUTH = "http://127.0.0.1:8000"
GATEWAY = "http://127.0.0.1:8010/mcp"
SCOPES = {"sam": "orders:read orders:read:all orders:refund tickets:read", "ana": "orders:read"}
CALLS = {"sam": [("inventory.search", {"text": "tent"}), ("tickets.search", {"text": "zip"})],
         "ana": [("inventory.search", {"text": "tent"}), ("orders.issue_refund", {"order_id": "K-1001", "reason": "x"}),
                 ("orders.lookup_order", {"order_id": "K-1002"})]}   # K-1002 is Ben's order


def first_line(result) -> str:
    return ("ERROR " if result.is_error else "") + result.content[0].text.splitlines()[0]


async def main() -> None:
    with httpx.Client() as http:
        tokens = {user: obtain_token(http, AUTH, user, GATEWAY, scope) for user, scope in SCOPES.items()}
    for user, token in tokens.items():
        async with Client(http_client_params(GATEWAY, token)) as client:
            names = sorted(t.name for t in (await client.list_tools()).tools)
            print(f"--- {user} sees {len(names)} tools: {', '.join(names)}")
            for name, args in CALLS[user]:
                print(f"{name}({', '.join(map(str, args.values()))}) -> {first_line(await client.call_tool(name, args))}")


anyio.run(main)
