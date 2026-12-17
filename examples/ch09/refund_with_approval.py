"""Chapter 09: the agent asks for a refund, and a person says yes or no.

The agent (llama3.2 on Ollama) runs as Sam, a support agent allowed to refund. The orders
server asks for confirmation before any refund; --auto answers it for a repeatable run.

    TOOLY_USER=sam uv run python examples/ch09/refund_with_approval.py --auto no
    TOOLY_USER=sam uv run python examples/ch09/refund_with_approval.py --auto yes
"""

import argparse

import anyio
from mcp import Client, types

from tooly.agent.loop import run_agent
from tooly.agent.mcp_tools import McpToolSet, stdio_params
from tooly.agent.model import OllamaModel

QUESTION = "The customer's Ridge 2 tent from order K-1001 leaks. Please refund the order."


def auto(answer: str):
    async def callback(context, params):
        print(f"  [server asks a person] {params.message}")
        print(f"  [person answers] {answer}")
        if answer == "yes":
            return types.ElicitResult(action="accept", content={"confirm": True})
        return types.ElicitResult(action="decline")
    return callback


async def main(answer: str) -> None:
    async with Client(stdio_params("tooly.servers.orders"), elicitation_callback=auto(answer)) as client:
        result = await run_agent(QUESTION, OllamaModel(), McpToolSet(client))
        for step in result.steps:
            flag = " (error)" if step["is_error"] else ""
            print(f"tool {step['tool']}({step['arguments']}){flag} -> {step['result']}")
        print(f"[{result.stop}] {result.answer}")
        refunds = [s for s in result.steps if s["tool"] == "issue_refund" and s["result"].startswith("refunded")]
        if refunds:
            again = await client.call_tool("issue_refund", refunds[-1]["arguments"])
            print(f"the same call again, same key -> {again.content[0].text}")


parser = argparse.ArgumentParser()
parser.add_argument("--auto", choices=["yes", "no"], required=True)
anyio.run(main, parser.parse_args().auto)
