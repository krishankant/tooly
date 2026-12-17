"""A tiny OAuth 2.1 authorization server: the company's identity provider, on your laptop.

It does the authorization-code flow with PKCE, for one registered client (the tooly CLI),
and issues tokens bound to one MCP server (the `resource`, RFC 8707).

One stand-in, said plainly: `/authorize` takes `login_as=<user>` instead of showing a login
page. A real identity provider asks for a password, MFA and consent at that step.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import time
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urlencode

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse
from starlette.routing import Route

from tooly.auth.tokens import TokenSigner
from tooly.auth.users import CLIENTS, USERS

CODE_LIFETIME_S = 60
TOKEN_LIFETIME_S = 900


@dataclass
class _Grant:
    client_id: str
    redirect_uri: str
    challenge: str
    subject: str
    scopes: list[str]
    resource: str
    created: float


def _error(error: str, description: str) -> JSONResponse:
    return JSONResponse({"error": error, "error_description": description}, status_code=400)


def _s256(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def build_auth_app(signer: TokenSigner, issuer: str, resources: list[str],
                   now: Callable[[], float] = time.time, ttl_s: int = TOKEN_LIFETIME_S) -> Starlette:
    """The auth server's web app. `resources` are the MCP servers it will issue tokens for."""
    grants: dict[str, _Grant] = {}

    async def metadata(request: Request) -> JSONResponse:
        return JSONResponse({
            "issuer": issuer,
            "authorization_endpoint": f"{issuer}/authorize",
            "token_endpoint": f"{issuer}/token",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code"],
            "code_challenge_methods_supported": ["S256"],
            "scopes_supported": sorted({s for u in USERS.values() for s in u.allowed_scopes}),
        })

    async def authorize(request: Request):
        q = request.query_params
        client = CLIENTS.get(q.get("client_id", ""))
        if client is None:
            return _error("invalid_client", "unknown client_id")
        if q.get("redirect_uri") not in client.redirect_uris:
            return _error("invalid_request", "redirect_uri is not registered for this client")
        if q.get("response_type") != "code":
            return _error("invalid_request", "response_type must be code")
        if q.get("code_challenge_method") != "S256" or not q.get("code_challenge"):
            return _error("invalid_request", "PKCE with code_challenge_method=S256 is required")
        user = USERS.get(q.get("login_as", ""))
        if user is None:
            return _error("invalid_request", "unknown user")
        scopes = q.get("scope", "").split()
        if not scopes or not set(scopes) <= user.allowed_scopes:
            return _error("invalid_scope", f"{user.name} may not have scope {q.get('scope', '')!r}")
        if q.get("resource") not in resources:
            return _error("invalid_target", "this server does not issue tokens for that resource")
        code = secrets.token_urlsafe(24)
        grants[code] = _Grant(client.client_id, q["redirect_uri"], q["code_challenge"], user.name,
                              scopes, q["resource"], now())
        return RedirectResponse(f"{q['redirect_uri']}?{urlencode({'code': code})}", status_code=302)

    async def token(request: Request) -> JSONResponse:
        form = await request.form()
        if form.get("grant_type") != "authorization_code":
            return _error("unsupported_grant_type", "only authorization_code is supported")
        grant = grants.pop(str(form.get("code", "")), None)  # pop: a code works once
        if grant is None:
            return _error("invalid_grant", "unknown or already used code")
        if now() - grant.created > CODE_LIFETIME_S:
            return _error("invalid_grant", "code expired")
        if form.get("client_id") != grant.client_id or form.get("redirect_uri") != grant.redirect_uri:
            return _error("invalid_grant", "client_id or redirect_uri does not match the authorization")
        if _s256(str(form.get("code_verifier", ""))) != grant.challenge:
            return _error("invalid_grant", "code_verifier does not match code_challenge")
        if form.get("resource") != grant.resource:
            return _error("invalid_target", "resource does not match the authorization")
        access_token = signer.issue(grant.subject, grant.scopes, grant.resource, ttl_s, now(), issuer=issuer)
        return JSONResponse({"access_token": access_token, "token_type": "Bearer",
                             "expires_in": ttl_s, "scope": " ".join(grant.scopes)})

    return Starlette(routes=[
        Route("/.well-known/oauth-authorization-server", metadata),
        Route("/authorize", authorize),
        Route("/token", token, methods=["POST"]),
    ])
