"""Access tokens: signed claims saying who, what they may do, for which server, until when.

Shaped like a JWT (header.payload.signature, base64url), signed with HMAC-SHA256 and a key
on this machine. A real identity provider signs with a private key and publishes the public
half (JWKS), so servers can check tokens without holding a secret; chapter 07 explains why.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
from dataclasses import dataclass

from tooly.state import var_dir

_HEADER = {"alg": "HS256", "typ": "tooly"}


@dataclass
class Claims:
    subject: str
    scopes: list[str]
    resource: str
    expires_at: int
    issued_at: int
    issuer: str = ""


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class TokenSigner:
    def __init__(self, key: bytes):
        self.key = key

    def _sign(self, signing_input: str) -> str:
        return _b64(hmac.new(self.key, signing_input.encode(), hashlib.sha256).digest())

    def issue(self, subject: str, scopes: list[str], resource: str, ttl_s: int, now: float,
              issuer: str = "") -> str:
        payload = {"iss": issuer, "sub": subject, "scope": " ".join(scopes), "aud": resource,
                   "iat": int(now), "exp": int(now) + ttl_s}
        signing_input = f"{_b64(json.dumps(_HEADER).encode())}.{_b64(json.dumps(payload).encode())}"
        return f"{signing_input}.{self._sign(signing_input)}"

    def verify(self, token: str, now: float) -> Claims | None:
        """The claims if the token is well-formed, signed with our key and not expired; otherwise None."""
        parts = token.split(".")
        if len(parts) != 3 or not all(parts):
            return None
        signing_input = f"{parts[0]}.{parts[1]}"
        # Compare bytes: compare_digest refuses non-ASCII str, and a refusal must never be a crash.
        if not hmac.compare_digest(self._sign(signing_input).encode(), parts[2].encode()):
            return None
        try:
            payload = json.loads(_unb64(parts[1]))
            claims = Claims(subject=payload["sub"], scopes=payload["scope"].split(),
                            resource=payload["aud"], expires_at=int(payload["exp"]),
                            issued_at=int(payload["iat"]), issuer=payload.get("iss", ""))
        except (ValueError, KeyError, TypeError, AttributeError):
            return None
        return claims if now < claims.expires_at else None


def signing_key() -> bytes:
    """The lab's signing key, in $TOOLY_VAR/auth.key: created once (owner-only), never overwritten."""
    path = var_dir() / "auth.key"
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return path.read_bytes()
    with os.fdopen(fd, "wb") as f:
        key = secrets.token_bytes(32)
        f.write(key)
    return key


def gateway_secret() -> str:
    """The gateway's client secret, in $TOOLY_VAR/gateway.secret: created once (owner-only), never overwritten.

    The auth server and the gateway both read it: a stand-in for a secret a real deployment
    would keep in a vault.
    """
    path = var_dir() / "gateway.secret"
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return path.read_text().strip()
    with os.fdopen(fd, "w") as f:
        secret = secrets.token_urlsafe(32)
        f.write(secret)
    return secret
