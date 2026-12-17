"""Chapter 00: the same tool, copied into two apps, a month apart.

Prints what each app's model would be told about the tool, and what each copy does with
the same three order ids.

Run:
    uv run python examples/ch00/compare.py
"""

import anyio
import ops_script
import support_bot

from tooly.agent.local_tools import LocalToolSet


async def main() -> None:
    for app in (support_bot, ops_script):
        [spec] = await LocalToolSet([app.lookup_order]).specs()
        print(f"== {app.__name__}: the model is told: {spec.description!r}")
        for order_id in ("K-1001", "k-1001", "K-9999"):
            outcome = await LocalToolSet([app.lookup_order]).call("lookup_order", {"order_id": order_id})
            print(f"   lookup_order({order_id!r}) -> {outcome.text}")


anyio.run(main)
