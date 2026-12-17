"""The client side of login: run the authorization-code flow with PKCE, without a browser."""

from __future__ import annotations

import base64
import hashlib
import secrets
from urllib.parse import parse_qs, urlparse

import httpx

REDIRECT_URI = "http://127.0.0.1/callback"


def obtain_token(http: httpx.Client, auth_url: str, user: str, resource: str, scope: str,
                 client_id: str = "tooly-cli", redirect_uri: str = REDIRECT_URI) -> str:
    """Log in as `user` and return an access token for `resource`. Raises on any refusal.

    `client_id` is a registered client's name, or the URL of the client's metadata document."""
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    reply = http.get(f"{auth_url}/authorize", params={
        "response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri,
        "code_challenge": challenge, "code_challenge_method": "S256",
        "scope": scope, "resource": resource, "login_as": user})
    if reply.status_code != 302:
        raise RuntimeError(f"authorize refused: {reply.text}")
    code = parse_qs(urlparse(reply.headers["location"]).query)["code"][0]
    reply = http.post(f"{auth_url}/token", data={
        "grant_type": "authorization_code", "code": code, "code_verifier": verifier,
        "client_id": client_id, "redirect_uri": redirect_uri, "resource": resource})
    if reply.status_code != 200:
        raise RuntimeError(f"token refused: {reply.text}")
    return reply.json()["access_token"]
