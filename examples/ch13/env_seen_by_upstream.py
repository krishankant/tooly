"""Chapter 13: what a stdio server can read from its environment, launched two ways.

1. Directly, with the SDK's defaults plus TOOLY_* (how chapters 04-10 start servers).
2. By the gateway, from an upstream entry in the config: only PATH, HOME and the entry's `env`.

The gateway process here holds a pretend secret (GATEWAY_DB_PASSWORD) to show it doesn't leak.

    uv run python examples/ch13/env_seen_by_upstream.py
"""

import json
import os
import sys
import tempfile

os.environ["TOOLY_VAR"] = tempfile.mkdtemp()
os.environ["TOOLY_USER"] = "sam"
os.environ["GATEWAY_DB_PASSWORD"] = "pretend-secret"

import anyio
from mcp import Client, StdioServerParameters
from mcp.client.stdio import get_default_environment

from tooly.gateway.config import Upstream
from tooly.gateway.proxy import connect_upstream

SERVER = """
import json, os
from mcp.server.mcpserver import MCPServer
srv = MCPServer("envy")

@srv.tool()
def seen() -> str:
    return json.dumps({"env": sorted(os.environ), "cwd": os.getcwd()})

srv.run()
"""


async def seen(client) -> dict:
    return json.loads((await client.call_tool("seen", {})).content[0].text)


async def main() -> None:
    env = {**get_default_environment(), **{k: v for k, v in os.environ.items() if k.startswith("TOOLY_")}}
    async with Client(StdioServerParameters(command=sys.executable, args=["-c", SERVER], env=env)) as client:
        direct = await seen(client)
    upstream = Upstream("envy", None, (sys.executable, "-c", SERVER), "third-party", {"ACME_REGION": "eu"})
    async with connect_upstream(upstream, None, False) as client:
        gated = await seen(client)
    var, here = os.path.realpath(os.environ["TOOLY_VAR"]), os.path.realpath(os.getcwd())
    for label, s in (("launched directly", direct), ("launched by the gateway", gated)):
        print(f"--- {label}: {len(s['env'])} variables")
        print("   ", ", ".join(s["env"]))
        print("    working directory:", os.path.realpath(s["cwd"]).replace(var, "$TOOLY_VAR").replace(here, "(this repo)"))
    print("GATEWAY_DB_PASSWORD visible:", "GATEWAY_DB_PASSWORD" in direct["env"], "/", "GATEWAY_DB_PASSWORD" in gated["env"])


anyio.run(main)
