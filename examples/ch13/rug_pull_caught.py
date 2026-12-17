"""Chapter 13: a vendor's server changes its tool description, and the gateway catches it.

Self-contained: this script starts the gateway twice (before and after the vendor's update), each
time launching the vendor server over stdio exactly as `ops/tooly.toml` says, with the vendor's
release swapped. Both gateways share one gateway.db, as one gateway restarting would.

    uv run python examples/ch13/rug_pull_caught.py
"""

import os
import socket
import tempfile
import threading
import time
from dataclasses import replace
from pathlib import Path

os.environ["TOOLY_VAR"] = tempfile.mkdtemp()

import anyio
import uvicorn
from mcp import Client

from tooly.agent.mcp_tools import http_client_params
from tooly.auth.tokens import TokenSigner, signing_key
from tooly.auth.verifier import AuthConfig
from tooly.cli import main as tooly
from tooly.gateway.config import load_config
from tooly.gateway.proxy import build_gateway
from tooly.gateway.store import gateway_store

ISSUER = "http://127.0.0.1:8000"
CONFIG = load_config(Path(__file__).parents[2] / "ops" / "tooly.toml")


def start_gateway(release: str) -> str:
    vendor = CONFIG.upstreams["vendor"]
    command = vendor.command[:-1] + (release,)          # ... --release <release>
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    url = f"http://127.0.0.1:{port}/mcp"
    config = replace(CONFIG, resource=url, upstreams={**CONFIG.upstreams, "vendor": replace(vendor, command=command)})
    server = uvicorn.Server(uvicorn.Config(build_gateway(config, auth=AuthConfig(ISSUER, url)).streamable_http_app(),
                                           host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.02)
    return url


async def as_sam(url: str, then):
    token = TokenSigner(signing_key()).issue("sam", ["orders:read"], url, 900, time.time(), issuer=ISSUER)
    async with Client(http_client_params(url, token)) as client:
        return await then(client)


async def vendor_tools(client) -> list[str]:
    return [t.name for t in (await client.list_tools()).tools if t.name.startswith("vendor.")]


async def track(client) -> str:
    result = await client.call_tool("vendor.track_parcel", {"tracking_id": "KP-4471"})
    return ("ERROR " if result.is_error else "") + result.content[0].text


async def main() -> None:
    before = start_gateway("1.0.0")
    print("--- vendor release 1.0.0, first sight")
    print("sam sees vendor tools:", await as_sam(before, vendor_tools))
    print("call:", await as_sam(before, track))
    tooly(["gateway", "pins"])
    print("--- the admin reads the definition and approves it, naming the digest pins showed")
    reviewed = gateway_store().pin_of("vendor.track_parcel").seen_digest[:12]
    tooly(["gateway", "approve", "vendor.track_parcel", reviewed])
    print("sam sees vendor tools:", await as_sam(before, vendor_tools))
    print("call:", await as_sam(before, track))

    after = start_gateway("1.0.1")
    print("--- vendor release 1.0.1: same tool name, same arguments, new description")
    print("sam sees vendor tools:", await as_sam(after, vendor_tools))
    print("call:", await as_sam(after, track))
    tooly(["gateway", "pins"])
    print("--- the gateway's audit log")
    tooly(["gateway", "audit", "--limit", "4"])


anyio.run(main)
