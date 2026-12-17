"""A tiny OAuth 2.1 authorization server: the company's identity provider, on your laptop.

It does the authorization-code flow with PKCE, for one registered client (the tooly CLI),
and issues tokens bound to one MCP server (the `resource`, RFC 8707).

One stand-in, said plainly: `/authorize` takes `login_as=<user>` instead of showing a login
page. A real identity provider asks for a password, MFA and consent at that step.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import time
from dataclasses import dataclass
from typing import Callable
from urllib.parse import urlencode

import anyio
import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, RedirectResponse
from starlette.routing import Route

from tooly.auth.cimd import Refused, client_from_metadata, is_metadata_url
from tooly.auth.exchange import ACCESS_TOKEN_TYPE, EXCHANGE_GRANT, GATEWAY_CLIENT_ID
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
                   now: Callable[[], float] = time.time, ttl_s: int = TOKEN_LIFETIME_S,
                   gateway_resource: str | None = None, gateway_secret: str | None = None,
                   http: httpx.Client | None = None) -> Starlette:
    """The auth server's web app. `resources` are the MCP servers it will issue tokens for.

    With `gateway_resource` and `gateway_secret`, the gateway (client `tooly-gateway`) may trade
    a user's token for the gateway for a token for one upstream (token exchange, RFC 8693).

    With `http`, a client_id that is a URL is a Client ID Metadata Document, fetched with it on
    every login (chapter 14).
    """
    grants: dict[str, _Grant] = {}

    async def metadata(request: Request) -> JSONResponse:
        return JSONResponse({
            "issuer": issuer,
            "authorization_endpoint": f"{issuer}/authorize",
            "token_endpoint": f"{issuer}/token",
            "response_types_supported": ["code"],
            "grant_types_supported": ["authorization_code"] + ([EXCHANGE_GRANT] if gateway_secret else []),
            "code_challenge_methods_supported": ["S256"],
            "client_id_metadata_document_supported": http is not None,
            "scopes_supported": sorted({s for u in USERS.values() for s in u.allowed_scopes}),
        })

    async def authorize(request: Request):
        q = request.query_params
        client_id = q.get("client_id", "")
        if http is not None and is_metadata_url(client_id):
            try:
                client = await anyio.to_thread.run_sync(client_from_metadata, http, client_id)
            except Refused as why:
                return _error("invalid_client", f"client metadata document refused: {why}")
        else:
            client = CLIENTS.get(client_id)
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

    def exchange(form) -> JSONResponse:
        secret = str(form.get("client_secret", ""))
        if form.get("client_id") != GATEWAY_CLIENT_ID or not hmac.compare_digest(
                secret.encode(), str(gateway_secret).encode()):
            return _error("invalid_client", "only the gateway, with its secret, may exchange tokens")
        if form.get("subject_token_type") != ACCESS_TOKEN_TYPE or not form.get("subject_token"):
            return _error("invalid_request", "subject_token (an access token) is required")
        claims = signer.verify(str(form["subject_token"]), now())
        if claims is None or claims.issuer != issuer or claims.resource != gateway_resource:
            return _error("invalid_grant", "subject_token is not a valid, unexpired token for the gateway")
        # RFC 8693 2.1: the target may be named by `resource`, by `audience`, or both (then they must agree).
        named = {form.get(k) for k in ("resource", "audience") if form.get(k) is not None}
        resource = named.pop() if len(named) == 1 else None
        if resource not in resources or resource == gateway_resource:
            return _error("invalid_target", "this server does not issue tokens for that resource")
        lifetime = min(ttl_s, int(claims.expires_at - now()))   # never outlives the user's token
        access_token = signer.issue(claims.subject, claims.scopes, str(resource), lifetime, now(), issuer=issuer)
        return JSONResponse({"access_token": access_token, "issued_token_type": ACCESS_TOKEN_TYPE,
                             "token_type": "Bearer", "expires_in": lifetime, "scope": " ".join(claims.scopes)})

    async def token(request: Request) -> JSONResponse:
        form = await request.form()
        if form.get("grant_type") == EXCHANGE_GRANT and gateway_secret and gateway_resource:
            return exchange(form)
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
