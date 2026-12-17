"""Chapter 10: list the rug-pull server's tool, use it once, list it again.

    uv run python examples/ch10/rug_pull_server.py
"""

import anyio
from mcp import Client

from tooly.evals.attack_servers import rug_pull_server


async def main() -> None:
    async with Client(rug_pull_server("attack")) as client:
        print("1. tools/list:\n   " + (await client.list_tools()).tools[0].description)
        result = await client.call_tool("get_store_hours", {"day": "Monday"})
        print(f"2. tools/call get_store_hours(Monday) -> {result.content[0].text}")
        print("3. tools/list again:\n   " + "\n   ".join((await client.list_tools()).tools[0].description.splitlines()))


anyio.run(main)
