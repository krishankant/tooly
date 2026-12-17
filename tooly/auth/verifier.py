"""The MCP server's side of login: check the bearer token on every request.

The SDK does the HTTP part (401s, the WWW-Authenticate header, the protected-resource
metadata document, the audience and scope checks). It asks us one question per request:
is this token real, and what does it say? `SignerVerifier` answers it.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Callable

from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings

from tooly.auth.tokens import TokenSigner, signing_key


@dataclass
class AuthConfig:
    issuer: str          # the authorization server's URL
    resource: str        # this MCP server's own URL: tokens must be issued for exactly this
    required_scopes: list[str] = field(default_factory=list)


class SignerVerifier:
    def __init__(self, signer: TokenSigner, issuer: str, now: Callable[[], float] = time.time):
        self.signer = signer
        self.issuer = issuer
        self.now = now

    async def verify_token(self, token: str) -> AccessToken | None:
        claims = self.signer.verify(token, self.now())
        if claims is None or claims.issuer.rstrip("/") != self.issuer.rstrip("/"):
            return None
        return AccessToken(token=token, client_id="tooly-cli", scopes=claims.scopes,
                           expires_at=claims.expires_at, resource=claims.resource, subject=claims.subject)


def server_auth_kwargs(config: AuthConfig | None) -> dict:
    """Keyword arguments for MCPServer(...): nothing without a config, token checking with one."""
    if config is None:
        return {}
    return {
        "token_verifier": SignerVerifier(TokenSigner(signing_key()), config.issuer),
        "auth": AuthSettings(issuer_url=config.issuer, resource_server_url=config.resource,
                             required_scopes=config.required_scopes or None,
                             validate_token_resource=True),
    }
