"""Chapter 02: MCP on the wire, by hand. No MCP client library, just JSON lines over a pipe.

Starts the orders server as a subprocess, writes JSON-RPC requests to its stdin one line
each, and prints what comes back on its stdout.

Run:
    uv run python examples/ch02/raw_wire.py
"""

from __future__ import annotations

import json
import subprocess
import sys

META = {
    "io.modelcontextprotocol/protocolVersion": "2026-07-28",
    "io.modelcontextprotocol/clientInfo": {"name": "raw-wire", "version": "0.1"},
    "io.modelcontextprotocol/clientCapabilities": {},
}


def request(id: int, method: str, params: dict | None = None) -> dict:
    """One JSON-RPC request. In 2026-07-28 every request carries its own version and client info."""
    return {"jsonrpc": "2.0", "id": id, "method": method, "params": {**(params or {}), "_meta": META}}


def exchange(lines: list[dict]) -> list[dict]:
    """Send each request as one line, read one reply line for each."""
    server = subprocess.Popen([sys.executable, "-m", "tooly.servers.orders"], text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    replies = []
    try:
        for line in lines:
            server.stdin.write(json.dumps(line) + "\n")
            server.stdin.flush()
            replies.append(json.loads(server.stdout.readline()))
    finally:
        server.stdin.close()
        server.wait(timeout=10)
    return replies


if __name__ == "__main__":
    sent = [
        request(1, "server/discover"),
        request(2, "tools/list"),
        request(3, "tools/call", {"name": "lookup_order", "arguments": {"order_id": "K-1001"}}),
        request(4, "tools/call", {"name": "lookup_order", "arguments": {"order_id": "K-9999"}}),
        request(5, "tools/call", {"arguments": {"order_id": "K-1001"}}),  # no tool name: a malformed request
    ]
    for out, back in zip(sent, exchange(sent)):
        print(">>> " + json.dumps(out))  # exactly the line written to the server's stdin
        print("<<< " + json.dumps(back) + "\n")  # the line read back from its stdout
