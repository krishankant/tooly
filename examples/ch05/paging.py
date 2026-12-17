"""Chapter 05: a list that comes in pages, and what happens with a wrong cursor.

Run:
    uv run python examples/ch05/paging.py
"""

import anyio
from mcp import Client

from tooly.agent.mcp_tools import stdio_params

ANA = "ana.ruiz@mail.example"


def show(label: str, result) -> str:
    body = result.content[0].text
    print(f"{label}  (isError={result.is_error})\n   " + "\n   ".join(body.splitlines()))
    return body


async def main() -> None:
    async with Client(stdio_params("tooly.servers.orders")) as client:
        first = show("list_orders(email=ANA, limit=1)", await client.call_tool("list_orders", {"email": ANA, "limit": 1}))
        cursor = first.split("next_cursor: ")[1].strip()
        show("\nlist_orders(email=ANA, limit=1, cursor=<from page 1>)",
             await client.call_tool("list_orders", {"email": ANA, "limit": 1, "cursor": cursor}))
        show("\nlist_orders(email=BEN, limit=1, cursor=<Ana's cursor>)",
             await client.call_tool("list_orders", {"email": "ben.okafor@mail.example", "limit": 1, "cursor": cursor}))


anyio.run(main)
