"""Chapter 06: one MCP request over HTTP, by hand, with every header shown.

Start the server first:   uv run tooly serve orders --port 8001
Then:                     uv run python examples/ch06/raw_http.py
"""

import json

import httpx

URL = "http://127.0.0.1:8001/mcp"
META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientInfo": {"name": "raw-http", "version": "1"},
        "io.modelcontextprotocol/clientCapabilities": {}}


def post(body: dict, headers: dict) -> None:
    reply = httpx.post(URL, json=body, headers=headers)
    print(">>> POST /mcp")
    for k, v in headers.items():
        print(f">>> {k}: {v}")
    print(">>> " + json.dumps(body))
    print(f"<<< {reply.status_code} {reply.reason_phrase}")
    print(f"<<< content-type: {reply.headers.get('content-type')}")
    print("<<< " + reply.text.strip())
    print()


body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
        "params": {"name": "lookup_order", "arguments": {"order_id": "K-1001"}, "_meta": META}}
base = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2026-07-28"}

post(body, {**base, "Mcp-Method": "tools/call", "Mcp-Name": "lookup_order"})
post(body, base)  # the same request without the Mcp-Method header
