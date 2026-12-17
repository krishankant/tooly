"""Chapter 04: one policy, reached three ways through the docs server.

1. as a resource: the app reads it and decides to put it in front of the model;
2. through a tool: the model decides to search;
3. in a prompt: the user picks a ready-made task that has the policy built in.

Run:
    uv run python examples/ch04/three_ways.py
"""

import anyio
from mcp import Client

from tooly.agent.mcp_tools import stdio_params


async def main() -> None:
    async with Client(stdio_params("tooly.servers.docs")) as client:
        listed = await client.list_resources()
        templates = await client.list_resource_templates()
        print("resources:", ", ".join(str(r.uri) for r in listed.resources))
        print("templates:", ", ".join(t.uri_template for t in templates.resource_templates))

        policy = await client.read_resource("kestrel://policies/returns")
        print("\n1. resource kestrel://policies/returns (first 3 lines):")
        print("   " + "\n   ".join(policy.contents[0].text.splitlines()[:3]))

        found = await client.call_tool("search_policies", {"query": "can I return a used tent for a refund"})
        print("\n2. tool search_policies('can I return a used tent for a refund'):")
        print("   " + "\n   ".join(found.content[0].text.splitlines()))

        prompts = await client.list_prompts()
        print("\n3. prompts:", ", ".join(p.name for p in prompts.prompts))
        prompt = await client.get_prompt("draft_refund_reply", {"order_id": "K-1001", "reason": "the tent leaks"})
        message = prompt.messages[0]
        print(f"   draft_refund_reply -> 1 {message.role} message, {len(message.content.text)} characters, starting:")
        print("   " + "\n   ".join(message.content.text.splitlines()[:2]))


anyio.run(main)
