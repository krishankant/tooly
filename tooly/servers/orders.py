"""Kestrel's orders server: read-only order tools over MCP.

Run it over stdio (an MCP client starts it as a subprocess):
    uv run python -m tooly.servers.orders
or over HTTP:
    uv run tooly serve orders --port 8001
"""

from __future__ import annotations

import base64
import hashlib
import json

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from tooly.auth.verifier import AuthConfig, server_auth_kwargs
from tooly.auth.principal import current_principal, orders_visible_to

def _describe(order: dict) -> str:
    items = ", ".join(order["items"])
    line = f"{order['order_id']}: {items}; total ${order['total']:.2f}; status {order['status']}"
    if order.get("delivered_on"):
        line += f" (delivered {order['delivered_on']})"
    return line


def lookup_order(order_id: str) -> str:
    """Look up one Kestrel order by its id, for example K-1001. Returns items, total and status."""
    order = orders_visible_to(current_principal()).get(order_id.strip().upper())
    # Someone else's order gets the same answer as one that doesn't exist: no existence leak.
    if order is None:
        raise ToolError(f"no order {order_id}; order ids look like K-1001")
    return _describe(order)


_CURSOR_ERROR = "cursor does not match this query; call again without a cursor"


def _query_key(email: str, status: str | None) -> str:
    return hashlib.sha256(f"{email}|{status}".encode()).hexdigest()[:12]


def _make_cursor(offset: int, key: str) -> str:
    return base64.urlsafe_b64encode(json.dumps({"o": offset, "q": key}).encode()).decode()


def _read_cursor(cursor: str, key: str) -> int:
    try:
        data = json.loads(base64.urlsafe_b64decode(cursor.encode()))
        offset = int(data["o"])
    except (ValueError, KeyError, TypeError):
        raise ToolError(_CURSOR_ERROR) from None
    if data.get("q") != key or offset < 0:
        raise ToolError(_CURSOR_ERROR)
    return offset


def list_orders(email: str, status: str | None = None, limit: int = 5, cursor: str | None = None) -> str:
    """List a customer's orders by their email address, oldest first, optionally only those with a
    status (processing, shipped or delivered). Returns at most `limit` orders; if there are more,
    the reply ends with next_cursor: pass it back as `cursor` to get the next page."""
    email = email.strip().lower()
    principal = current_principal()
    if "orders:read:all" not in principal.scopes and email != principal.email:
        raise ToolError("you can only list your own orders")
    key = _query_key(email, status)
    matches = [o for o in orders_visible_to(principal).values()
               if o["email"] == email and (status is None or o["status"] == status)]
    if not matches:
        return f"no orders for {email}" + (f" with status {status}" if status else "")
    start = _read_cursor(cursor, key) if cursor else 0
    limit = max(1, min(limit, 20))
    page = matches[start:start + limit]
    if not page:
        raise ToolError(_CURSOR_ERROR)
    lines = [_describe(o) for o in page]
    end = start + len(page)
    lines.append(f"showing {start + 1}–{end} of {len(matches)}")
    if end < len(matches):
        lines.append(f"next_cursor: {_make_cursor(end, key)}")
    return "\n".join(lines)


def build(auth: AuthConfig | None = None) -> MCPServer:
    """A fresh orders server. stdio uses `server` below; HTTP serving builds its own."""
    srv = MCPServer(
        "kestrel-orders",
        instructions="Kestrel Outfitters' orders. Read-only: look orders up, never change them.",
        **server_auth_kwargs(auth),
    )
    for tool in (lookup_order, list_orders):
        srv.tool()(tool)
    return srv


server = build()

if __name__ == "__main__":
    server.run()
