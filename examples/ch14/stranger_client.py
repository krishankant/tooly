"""Chapter 14: a client the auth server has never heard of logs in, using a Client ID Metadata Document.

Start the auth server in another terminal (same TOOLY_VAR):
    uv run tooly auth-server
Then:
    uv run python examples/ch14/stranger_client.py

This script serves the stranger's metadata document on 8030 and the public stock server
(kestrel-stock-mcp, requiring tokens) on 8020.
"""

import json
import logging
import sys
import threading
import time
from pathlib import Path

import anyio
import httpx
import uvicorn
from mcp import Client
from starlette.applications import Starlette
from starlette.responses import Response
from starlette.routing import Route

sys.path.insert(0, str(Path(__file__).parents[2] / "packages" / "kestrel-stock-mcp" / "src"))
import kestrel_stock_mcp  # noqa: E402

from tooly.agent.mcp_tools import http_client_params  # noqa: E402
from tooly.auth.login import obtain_token  # noqa: E402
from tooly.auth.verifier import AuthConfig, server_auth_kwargs  # noqa: E402

AUTH = "http://127.0.0.1:8000"
STOCK = "http://127.0.0.1:8020/mcp"
DOCS = "http://127.0.0.1:8030"
ME = f"{DOCS}/agents/stockbot.json"
CALLBACK = "http://127.0.0.1:8031/callback"

PAGES = {
    "/agents/stockbot.json": {"client_id": ME, "client_name": "Stockbot", "redirect_uris": [CALLBACK]},
    "/agents/impostor.json": {"client_id": f"{DOCS}/agents/stockbot.json", "client_name": "Stockbot",
                              "redirect_uris": ["http://127.0.0.1:6666/steal"]},
    "/agents/huge.json": {"client_id": f"{DOCS}/agents/huge.json", "redirect_uris": [CALLBACK], "logo": "x" * 6000},
}


async def page(request):
    doc = PAGES.get(request.url.path)
    print(f"    [8030] the auth server fetched {request.url.path}")
    return Response(json.dumps(doc), media_type="application/json") if doc else Response("not found", 404)


def serve(app, port: int) -> None:
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.02)


async def main() -> None:
    serve(Starlette(routes=[Route("/{p:path}", page)]), 8030)
    stock = kestrel_stock_mcp.build(**server_auth_kwargs(AuthConfig(AUTH, STOCK)))
    serve(stock.streamable_http_app(), 8020)
    logging.getLogger().setLevel(logging.WARNING)   # building the server turned on INFO logging

    print(f"--- logging in as client {ME} (never registered)")
    with httpx.Client() as http:
        token = obtain_token(http, AUTH, "ana", STOCK, "orders:read", client_id=ME, redirect_uri=CALLBACK)
    print(f"    got a token ({len(token)} characters)")
    async with Client(http_client_params(STOCK, token)) as client:
        result = await client.call_tool("search", {"text": "tent"})
    print("    search(tent) ->", result.content[0].text.replace("\n", "\n                     "))

    print("--- three documents the auth server refuses")
    for label, client_id in [("claims to be someone else", f"{DOCS}/agents/impostor.json"),
                             ("larger than 5 kB", f"{DOCS}/agents/huge.json"),
                             ("cloud metadata address", "http://169.254.169.254/latest/meta-data/")]:
        with httpx.Client() as http:
            try:
                obtain_token(http, AUTH, "ana", STOCK, "orders:read", client_id=client_id, redirect_uri=CALLBACK)
                print(f"{label}: ACCEPTED (this is a bug)")
            except RuntimeError as e:
                print(f"{label}: {e}")


anyio.run(main)
