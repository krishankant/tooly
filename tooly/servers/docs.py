"""Kestrel's docs server: the same policies offered three ways.

- as **resources** (the app decides what to read and puts it in context),
- through a **tool** (`search_policies`: the model decides when to search),
- in a **prompt** (`draft_refund_reply`: the user picks a ready-made task).

Run it over stdio:
    uv run python -m tooly.servers.docs
"""

from __future__ import annotations

import re

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ResourceError

from tooly.data import policy_docs

server = MCPServer("kestrel-docs", instructions="Kestrel Outfitters' customer policies (returns, shipping, ...).")


def _register_static(stem: str) -> None:
    @server.resource(f"kestrel://policies/{stem}", name=stem, mime_type="text/markdown",
                     description=f"Kestrel's {stem} policy")
    def read() -> str:
        return policy_docs()[stem]


for _stem in policy_docs():
    _register_static(_stem)


@server.resource("kestrel://policies/{stem}", name="policy", mime_type="text/markdown",
                 description="Any Kestrel policy by name, for example kestrel://policies/returns")
def policy(stem: str) -> str:
    docs = policy_docs()
    if stem not in docs:
        raise ResourceError(f"no policy {stem!r}; policies: {', '.join(docs)}")
    return docs[stem]


def _words(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]+", text.lower()))


@server.tool()
def search_policies(query: str, limit: int = 3) -> str:
    """Search Kestrel's policies (returns, shipping, warranty, sizing, ...). Returns the best
    matching policy names, best first, each with its first line that mentions the query."""
    query_words = _words(query)
    scored = []
    for stem, text in policy_docs().items():
        score = len(query_words & _words(text))
        if score:
            scored.append((-score, stem, text))
    if not scored:
        return f"no policy mentions {query}"
    lines = []
    for _, stem, text in sorted(scored)[:limit]:
        first = next((line.strip() for line in text.splitlines() if query_words & _words(line)), "")
        lines.append(f"{stem}: {first}")
    return "\n".join(lines)


@server.prompt()
def draft_refund_reply(order_id: str, reason: str) -> str:
    """Draft a polite reply to a customer asking for a refund, citing the returns policy."""
    return (f"A customer wants a refund for order {order_id}. Their reason: {reason}.\n"
            "Write a short, polite reply that says what happens next, and cite the returns policy below.\n\n"
            f"{policy_docs()['returns']}")


if __name__ == "__main__":
    server.run()
