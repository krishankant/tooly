"""Chapter 06: two clients use one HTTP server at the same time.

Start the server first, in another terminal:
    uv run tooly serve orders --port 8001
Then:
    uv run python examples/ch06/two_clients.py
"""

import time

import anyio
from mcp import Client

URL = "http://127.0.0.1:8001/mcp"


async def client(name: str, order_ids: list[str], log: list[str], start: float) -> None:
    async with Client(URL) as c:
        for order_id in order_ids:
            result = await c.call_tool("lookup_order", {"order_id": order_id})
            log.append(f"{time.monotonic() - start:6.3f}s  client {name}: {result.content[0].text}")


async def main() -> None:
    log: list[str] = []
    start = time.monotonic()
    async with anyio.create_task_group() as tg:
        tg.start_soon(client, "A", ["K-1001", "K-1003", "K-1005"], log, start)
        tg.start_soon(client, "B", ["K-1002", "K-1004", "K-1006"], log, start)
    print("\n".join(log))
    print(f"6 calls from 2 clients in {time.monotonic() - start:.3f}s")


anyio.run(main)
