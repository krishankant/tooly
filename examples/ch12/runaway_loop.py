"""Chapter 12: a model stuck in a loop, calling the same tool again and again. SCRIPTED, not a real model.

Needs the same terminals as trace_a_refund.py (TOOLY_TRACE is optional here).
    uv run python examples/ch12/runaway_loop.py
"""

import anyio
import httpx
from mcp import Client

from tooly.agent.loop import run_agent
from tooly.agent.mcp_tools import McpToolSet, http_client_params
from tooly.agent.model import FakeModel, ModelReply, ToolCall
from tooly.auth.login import obtain_token

AUTH = "http://127.0.0.1:8000"
GATEWAY = "http://127.0.0.1:8010/mcp"
LOOPS = 25

stuck_model = FakeModel(
    [ModelReply(text="", tool_calls=[ToolCall(str(i), "inventory.search", '{"text": "tent"}')]) for i in range(LOOPS)]
    + [ModelReply(text="I couldn't finish.")])


async def main() -> None:
    with httpx.Client() as http:
        token = obtain_token(http, AUTH, "ana", GATEWAY, "orders:read")
    async with Client(http_client_params(GATEWAY, token)) as client:
        result = await run_agent("Which tents are in stock?", stuck_model, McpToolSet(client), max_steps=LOOPS + 1)
    ok = [i + 1 for i, s in enumerate(result.steps) if not s["is_error"]]
    refused = [i + 1 for i, s in enumerate(result.steps) if s["is_error"]]
    print(f"{LOOPS} calls of inventory.search as ana (team storefront, limit 20 a minute)")
    print(f"answered: calls {ok[0]}-{ok[-1]} ({len(ok)})" if ok else "answered: none")
    print(f"refused:  {len(refused)}, first at call {refused[0] if refused else '-'}")
    if refused:
        print(f"what the model was told at call {refused[0]}: {result.steps[refused[0] - 1]['result']}")


anyio.run(main)
