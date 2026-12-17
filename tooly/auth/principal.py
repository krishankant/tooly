"""Who is calling, and which orders they may see. Every order reader goes through here.

Over HTTP the caller is whoever the verified token says. Over stdio there is no token: the
spec says stdio servers take credentials from the environment, so TOOLY_USER names the user.
With TOOLY_USER unset, the caller is the local operator, who may read every order and change
nothing (that keeps chapters 01-05's stdio examples working).
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.mcpserver.exceptions import ToolError

from tooly.auth.users import USERS
from tooly.data import load_seed

OPERATOR_SCOPES = frozenset({"orders:read", "orders:read:all"})


@dataclass(frozen=True)
class Principal:
    subject: str
    email: str | None
    scopes: frozenset[str]


def current_principal() -> Principal:
    token = get_access_token()
    if token is not None:
        user = USERS.get(token.subject or "")
        return Principal(token.subject or "", user.email if user else None, frozenset(token.scopes))
    name = os.environ.get("TOOLY_USER")
    if name is None:
        return Principal("operator", None, OPERATOR_SCOPES)
    if name not in USERS:
        raise ToolError(f"TOOLY_USER={name!r} is not a user; users: {', '.join(USERS)}")
    user = USERS[name]
    return Principal(user.name, user.email, user.allowed_scopes)


def orders_visible_to(p: Principal) -> dict[str, dict]:
    """The orders this caller may see, by id: all of them with orders:read:all, their own with orders:read."""
    orders = load_seed()["orders"]
    if "orders:read:all" in p.scopes:
        return {o["order_id"]: o for o in orders}
    if "orders:read" in p.scopes and p.email:
        return {o["order_id"]: o for o in orders if o["email"] == p.email}
    return {}
