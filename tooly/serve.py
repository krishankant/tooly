"""Serve an MCP server over Streamable HTTP, so many clients can reach it over the network.

The SDK turns a server into a Starlette web app (one endpoint, `/mcp`); uvicorn runs it.
"""

from __future__ import annotations

import os

import uvicorn
from mcp.server.mcpserver import MCPServer
from starlette.applications import Starlette


def http_app(server: MCPServer) -> Starlette:
    """The web app for one server: POST /mcp for every request."""
    return server.streamable_http_app()


def maybe_trace(service: str) -> None:
    """With TOOLY_TRACE set, this process's spans are appended to $TOOLY_VAR/traces.jsonl (chapter 12)."""
    if os.environ.get("TOOLY_TRACE"):
        from tooly.gateway.tracing import setup_tracing
        from tooly.state import var_dir
        setup_tracing(var_dir() / "traces.jsonl", service)


def run_http(server: MCPServer, host: str = "127.0.0.1", port: int = 8001) -> None:
    """Serve until interrupted. Binds to localhost by default: nothing outside this machine can connect."""
    maybe_trace(server.name)
    print(f"serving {server.name} at http://{host}:{port}/mcp", flush=True)
    uvicorn.run(http_app(server), host=host, port=port, log_level="warning")
