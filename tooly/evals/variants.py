"""Two versions of the same three tools, for chapter 05's eval.

The versions differ ONLY in names and descriptions (tool and parameter). The parameters,
their types, which are required, and the order of the tools are identical, so any
difference in the model's choices comes from the wording.
"""

from __future__ import annotations

from tooly.agent.model import ToolSpec


def _params(props: dict[str, tuple[str, str]], required: list[str]) -> dict:
    return {"type": "object",
            "properties": {name: {"type": typ, "description": desc} for name, (typ, desc) in props.items()},
            "required": required}


CLEAR = [
    ToolSpec("lookup_order",
             "Look up one Kestrel order by its order id (ids look like K-1001). Returns items, total and status.",
             _params({"order_id": ("string", "The order id, for example K-1001")}, ["order_id"])),
    ToolSpec("list_orders",
             "List all orders placed by one customer, found by their email address. Optionally only orders "
             "with a status: processing, shipped or delivered.",
             _params({"email": ("string", "The customer's email address"),
                      "status": ("string", "Optional: processing, shipped or delivered")}, ["email"])),
    ToolSpec("search_policies",
             "Search Kestrel's customer policies (returns, refunds, shipping, warranty, sizing) for a question "
             "about the rules. Not for questions about a specific order.",
             _params({"query": ("string", "What the customer wants to know, in a few words")}, ["query"])),
]

VAGUE = [
    ToolSpec("get", "Gets a record.", _params({"order_id": ("string", "id")}, ["order_id"])),
    ToolSpec("get_list", "Gets a list.", _params({"email": ("string", "key"), "status": ("string", "filter")},
                                                 ["email"])),
    ToolSpec("find", "Finds things.", _params({"query": ("string", "text")}, ["query"])),
]

VARIANTS: dict[str, list[ToolSpec]] = {"vague": VAGUE, "clear": CLEAR}
