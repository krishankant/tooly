"""Chapter 07: one good call, then three refused ones.

Start, each in its own terminal (the auth server issues 5-second tokens for this demo):
    uv run tooly auth-server --ttl 5
    uv run tooly serve orders --port 8001 --auth http://127.0.0.1:8000
    uv run tooly serve docs --port 8002 --auth http://127.0.0.1:8000
Then:
    uv run python examples/ch07/three_refusals.py
"""

import time

import httpx

from tooly.auth.login import obtain_token

AUTH = "http://127.0.0.1:8000"
ORDERS = "http://127.0.0.1:8001/mcp"
DOCS = "http://127.0.0.1:8002/mcp"
META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientInfo": {"name": "ch07", "version": "1"},
        "io.modelcontextprotocol/clientCapabilities": {}}


def call_orders(label: str, token: str | None) -> None:
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "lookup_order", "arguments": {"order_id": "K-1001"}, "_meta": META}}
    headers = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2026-07-28",
               "Mcp-Method": "tools/call", "Mcp-Name": "lookup_order"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    reply = httpx.post(ORDERS, json=body, headers=headers)
    print(f"{label}\n    -> {reply.status_code}")
    if "www-authenticate" in reply.headers:
        print(f"    WWW-Authenticate: {reply.headers['www-authenticate']}")
    print(f"    {reply.text[:110]}")


with httpx.Client() as http:
    orders_token = obtain_token(http, AUTH, "ana", ORDERS, "orders:read")
    docs_token = obtain_token(http, AUTH, "ana", DOCS, "orders:read")

call_orders("1. ana's token for the orders server", orders_token)
call_orders("2. no token", None)
call_orders("3. ana's token for the docs server, sent to the orders server", docs_token)
time.sleep(6)
call_orders("4. ana's orders token again, 6 seconds later (it lived 5)", orders_token)
