"""OAuth 2.0 Token Exchange (RFC 8693), the gateway's side.

The gateway holds a user's token for *itself* (audience: the gateway). To call an upstream
server for that user it trades that token for a new one whose audience is that one upstream:
same user, same scopes, never longer-lived. The user's own token never leaves the gateway.
"""

from __future__ import annotations

import time
from typing import Callable

import httpx

EXCHANGE_GRANT = "urn:ietf:params:oauth:grant-type:token-exchange"
ACCESS_TOKEN_TYPE = "urn:ietf:params:oauth:token-type:access_token"
GATEWAY_CLIENT_ID = "tooly-gateway"


class ExchangeError(Exception):
    """The auth server refused the exchange; the message starts with its OAuth error code."""


def exchange_token(http: httpx.Client, auth_url: str, subject_token: str, resource: str,
                   client_secret: str, now: Callable[[], float] = time.time) -> tuple[str, float]:
    """A token for `resource` acting as the subject_token's user, and when it expires (Unix seconds)."""
    reply = http.post(f"{auth_url}/token", data={
        "grant_type": EXCHANGE_GRANT, "subject_token": subject_token,
        "subject_token_type": ACCESS_TOKEN_TYPE, "resource": resource,
        "client_id": GATEWAY_CLIENT_ID, "client_secret": client_secret})
    body = reply.json()
    if reply.status_code != 200:
        raise ExchangeError(f"{body.get('error')}: {body.get('error_description')}")
    return body["access_token"], now() + body["expires_in"]
