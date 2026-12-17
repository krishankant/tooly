"""Serve an MCP server over Streamable HTTP, so many clients can reach it over the network.

The SDK turns a server into a Starlette web app (one endpoint, `/mcp`); uvicorn runs it.
"""

from __future__ import annotations

import uvicorn
from mcp.server.mcpserver import MCPServer
from starlette.applications import Starlette


def http_app(server: MCPServer) -> Starlette:
    """The web app for one server: POST /mcp for every request."""
    return server.streamable_http_app()


def run_http(server: MCPServer, host: str = "127.0.0.1", port: int = 8001) -> None:
    """Serve until interrupted. Binds to localhost by default: nothing outside this machine can connect."""
    print(f"serving {server.name} at http://{host}:{port}/mcp", flush=True)
    uvicorn.run(http_app(server), host=host, port=port, log_level="warning")
