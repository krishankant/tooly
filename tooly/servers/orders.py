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

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ElicitRequest, ElicitRequestFormParams, InputRequiredResult

from tooly.auth.verifier import AuthConfig, server_auth_kwargs
from tooly.refunds import Refund, existing_refund_store, refund_store
from tooly.auth.principal import current_principal, orders_visible_to

def _describe(order: dict) -> str:
    items = ", ".join(order["items"])
    line = f"{order['order_id']}: {items}; total ${order['total']:.2f}; status {order['status']}"
    if order.get("delivered_on"):
        line += f" (delivered {order['delivered_on']})"
    store = existing_refund_store()  # reading never creates the refunds database
    refund = store.find_by_order(order["order_id"]) if store else None
    if refund:
        line += f"; refunded ${refund.amount:.2f} on {refund.day}"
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


def _refunded(refund: Refund) -> str:
    return f"refunded ${refund.amount:.2f} for {refund.order_id} (key {refund.key}) on {refund.day}"


def _fingerprint(order_id: str, amount: float, reason: str) -> str:
    return hashlib.sha256(f"{order_id}|{amount:.2f}|{reason}".encode()).hexdigest()[:16]


CONFIRM_SCHEMA = {"type": "object", "properties": {"confirm": {"type": "boolean"}}, "required": ["confirm"]}


def issue_refund(order_id: str, reason: str, ctx: Context, amount: float | None = None,
                 idempotency_key: str | None = None, dry_run: bool = False) -> str | InputRequiredResult:
    """Refund a delivered order to the customer's original payment method. Needs the orders:refund
    permission, and a person confirms every refund before it happens. amount defaults to the order
    total. Leave idempotency_key empty: a repeated call for the same refund never refunds twice.
    Use dry_run to check what would happen without changing anything."""
    principal = current_principal()
    if "orders:refund" not in principal.scopes:
        raise ToolError("you may not issue refunds")
    order_id = order_id.strip().upper()
    order = orders_visible_to(principal).get(order_id)
    if order is None:
        raise ToolError(f"no order {order_id}; order ids look like K-1001")
    amount = order["total"] if amount is None else round(float(amount), 2)
    if not idempotency_key:  # the program, not the model, owns the key: derive it from the request
        idempotency_key = "auto-" + _fingerprint(order_id, amount, reason)
    store = refund_store()

    earlier = store.find_by_key(idempotency_key)
    if earlier is not None:  # a retry: answer exactly as the first time, change nothing
        if (earlier.order_id, earlier.amount, earlier.reason) != (order_id, amount, reason):
            raise ToolError(f"idempotency key {idempotency_key!r} was already used with different arguments")
        return _refunded(earlier)
    done = store.find_by_order(order_id)
    if done is not None:
        raise ToolError(f"{order_id} was already refunded on {done.day} (key {done.key})")
    if order["status"] != "delivered":
        raise ToolError(f"{order_id} is {order['status']}: only delivered orders can be refunded")
    if not 0 < amount <= order["total"]:
        raise ToolError(f"${amount:.2f} is more than the order total (${order['total']:.2f}) or not positive")
    if dry_run:
        return f"dry run: would refund ${amount:.2f} for {order_id} to {order['email']}; nothing changed"

    # A person confirms. In 2026-07-28 the server can't send a request in the middle of a call:
    # it answers "input required", and the client calls again with the person's answer.
    if ctx.protocol_version != "2026-07-28":
        raise ToolError("refunds need a client speaking protocol 2026-07-28 to ask for confirmation; "
                        f"this client speaks {ctx.protocol_version}")
    capabilities = ctx.client_capabilities
    if capabilities is None or capabilities.elicitation is None:
        raise ToolError("this tool needs a client that can ask the user to confirm (elicitation)")
    fingerprint = _fingerprint(order_id, amount, reason)
    answers = ctx.input_responses
    if not answers:
        message = f"Refund ${amount:.2f} for order {order_id} to {order['email']}? Reason: {reason}"
        return InputRequiredResult(
            input_requests={"confirm": ElicitRequest(params=ElicitRequestFormParams(
                message=message, requested_schema=CONFIRM_SCHEMA))},
            request_state=fingerprint)  # the SDK seals this; we check it on the way back
    if ctx.request_state != fingerprint:
        raise ToolError("the confirmation was for a different refund; call again without an answer")
    answer = answers.get("confirm")
    if answer is None or answer.action == "cancel":
        return "not refunded: cancelled"
    # Only a real boolean true moves money: a string "no" is truthy.
    if answer.action != "accept" or (answer.content or {}).get("confirm") is not True:
        return "not refunded: declined"
    try:
        refund = store.record(idempotency_key, order_id, amount, reason, principal.subject)
    except Exception as e:  # the transaction rolled back: nothing was written
        raise ToolError(f"refund not recorded: {e}") from None
    return _refunded(refund)


def build(auth: AuthConfig | None = None) -> MCPServer:
    """A fresh orders server. stdio uses `server` below; HTTP serving builds its own."""
    srv = MCPServer(
        "kestrel-orders",
        instructions="Kestrel Outfitters' orders: look orders up; refunds need permission and a person's confirmation.",
        **server_auth_kwargs(auth),
    )
    for tool in (lookup_order, list_orders, issue_refund):
        srv.tool()(tool)
    return srv


server = build()

if __name__ == "__main__":
    server.run()
