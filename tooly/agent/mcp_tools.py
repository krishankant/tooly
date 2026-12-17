"""The bridge from the agent loop to MCP servers: their tools become the model's tools.

The agent doesn't know or care that a tool lives in another process. It asks an MCP
client for the list of tools, shows them to the model, and calls them through the client.
"""

from __future__ import annotations

import os
import sys

from mcp import Client, StdioServerParameters
from mcp.client.stdio import get_default_environment
from mcp.client.streamable_http import create_mcp_http_client, streamable_http_client

from tooly.agent.loop import ToolOutcome
from tooly.agent.model import ToolSpec


def stdio_params(module: str) -> StdioServerParameters:
    """Start `python -m <module>` as a subprocess and talk MCP over its stdin and stdout.

    The SDK starts servers with a minimal environment; the TOOLY_* settings (who the user is,
    where state lives) are passed on, because a stdio server takes its credentials from there.
    """
    env = {**get_default_environment(), **{k: v for k, v in os.environ.items() if k.startswith("TOOLY_")}}
    return StdioServerParameters(command=sys.executable, args=["-m", module], env=env)


def http_client_params(url: str, token: str | None = None):
    """Connect to an MCP server over Streamable HTTP, sending `Authorization: Bearer <token>` if given."""
    headers = {"Authorization": f"Bearer {token}"} if token else None
    return streamable_http_client(url, http_client=create_mcp_http_client(headers=headers))


class McpToolSet:
    def __init__(self, client: Client):
        self.client = client

    async def specs(self) -> list[ToolSpec]:
        listed = await self.client.list_tools()
        return [ToolSpec(name=t.name, description=t.description or "", parameters=t.input_schema)
                for t in listed.tools]

    async def call(self, name: str, arguments: dict) -> ToolOutcome:
        result = await self.client.call_tool(name, arguments)
        text = "\n".join(block.text for block in result.content if block.type == "text")
        return ToolOutcome(text=text, is_error=bool(result.is_error))


class CombinedToolSet:
    """Several tool sets shown to the model as one list; each call goes to the set that owns the name."""

    def __init__(self, toolsets: list):
        self.toolsets = toolsets
        self._owner: dict[str, object] = {}

    async def specs(self) -> list[ToolSpec]:
        all_specs = []
        for toolset in self.toolsets:
            for spec in await toolset.specs():
                self._owner.setdefault(spec.name, toolset)
                all_specs.append(spec)
        return all_specs

    async def call(self, name: str, arguments: dict) -> ToolOutcome:
        if not self._owner:
            await self.specs()
        return await self._owner[name].call(name, arguments)
