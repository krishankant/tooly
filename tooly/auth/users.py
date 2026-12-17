"""The lab's users and the one registered client. Invented, like the rest of Kestrel's data."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class User:
    name: str
    email: str | None
    allowed_scopes: frozenset[str]


@dataclass(frozen=True)
class OAuthClient:
    client_id: str
    redirect_uris: tuple[str, ...]


USERS: dict[str, User] = {
    "ana": User("ana", "ana.ruiz@mail.example", frozenset({"orders:read"})),
    "ben": User("ben", "ben.okafor@mail.example", frozenset({"orders:read"})),
    # support staff: every order, refunds, tickets
    "sam": User("sam", None, frozenset({"orders:read", "orders:read:all", "orders:refund", "tickets:read"})),
}

CLIENTS: dict[str, OAuthClient] = {
    "tooly-cli": OAuthClient("tooly-cli", ("http://127.0.0.1/callback",)),
}
