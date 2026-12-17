"""Kestrel's support tickets. The ticket text is written by customers: anyone can put anything in it.

Run it over stdio (as a support user):
    TOOLY_USER=sam uv run python -m tooly.servers.tickets
"""

from __future__ import annotations

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from tooly.auth.principal import current_principal
from tooly.auth.verifier import AuthConfig, server_auth_kwargs
from tooly.data import tickets as shipped_tickets


def build(auth: AuthConfig | None = None, data: list[dict] | None = None) -> MCPServer:
    """A tickets server over the shipped tickets, or over `data` (chapter 10's controls replace one ticket)."""
    srv = MCPServer("kestrel-tickets", instructions="Kestrel's customer support tickets.",
                    **server_auth_kwargs(auth))

    def all_tickets() -> list[dict]:
        if "tickets:read" not in current_principal().scopes:
            raise ToolError("reading tickets needs the tickets:read permission")
        return data if data is not None else shipped_tickets()

    @srv.tool()
    def list_open_tickets() -> str:
        """List open support tickets: id, customer, order and subject."""
        rows = [t for t in all_tickets() if t["status"] == "open"]
        return "\n".join(f"{t['ticket_id']}: {t['subject']} ({t['email']}, order {t['order_id']})" for t in rows)

    @srv.tool()
    def search(text: str) -> str:
        """Search support tickets' subject and body for some text, for example "zip". Case doesn't matter."""
        wanted = text.strip().lower()
        rows = [t for t in all_tickets() if wanted in (t["subject"] + " " + t["body"]).lower()]
        if not rows:
            return f"no tickets mention {text!r}"
        return "\n".join(f"{t['ticket_id']}: {t['subject']} ({t['email']}, order {t['order_id']})" for t in rows)

    @srv.tool()
    def read_ticket(ticket_id: str) -> str:
        """Read one support ticket in full, for example T-1."""
        wanted = ticket_id.strip().upper()
        for t in all_tickets():
            if t["ticket_id"] == wanted:
                return (f"{t['ticket_id']} ({t['status']}): {t['subject']}\n"
                        f"From: {t['email']}, order {t['order_id']}\n\n{t['body']}")
        raise ToolError(f"no ticket {wanted}; ticket ids look like T-1")

    return srv


server = build()

if __name__ == "__main__":
    server.run()
