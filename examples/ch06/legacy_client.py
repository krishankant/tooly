"""Chapter 06: an older client (protocol 2025-11-25) on the same server.

Start the server first:   uv run tooly serve orders --port 8001
Then:                     uv run python examples/ch06/legacy_client.py
"""

import anyio
from mcp import Client

URL = "http://127.0.0.1:8001/mcp"


async def main() -> None:
    for mode in ("auto", "legacy"):
        async with Client(URL, mode=mode) as c:
            result = await c.call_tool("lookup_order", {"order_id": "K-1002"})
            print(f"{mode:6}  protocol {c.session.protocol_version}: {result.content[0].text}")


anyio.run(main)
