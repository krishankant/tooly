"""Client ID Metadata Documents (CIMD): how an auth server can accept a client it has never seen.

The client's id is a URL. At that URL the client publishes a small JSON document naming itself
and the redirect URIs it may use. The auth server fetches the document while handling the login,
checks it, and treats the client as registered for that one request. Nothing is stored.

Fetching a URL that a stranger chose is dangerous: the stranger can point the auth server at
something only the auth server can reach (an internal admin page, a cloud metadata address).
So every rule below refuses; any doubt means no client. In this lab the one allowed host is
127.0.0.1 and plain http is allowed. A production server requires https (the document says who
the client is, so it must come from the domain it claims) and refuses private and link-local
addresses after resolving the name.
"""

from __future__ import annotations

import json
from urllib.parse import urlparse

import httpx

from tooly.auth.users import OAuthClient

LAB_HOSTS = {"127.0.0.1"}
MAX_BYTES = 5 * 1024
TIMEOUT_S = 5.0


class Refused(Exception):
    """Why a metadata document can't be used."""


def is_metadata_url(client_id: str) -> bool:
    return client_id.startswith(("http://", "https://"))


def _fetch(http: httpx.Client, client_id: str) -> bytes:
    url = urlparse(client_id)
    if url.scheme not in ("http", "https"):
        raise Refused("the client_id must be an http(s) URL")
    if url.hostname not in LAB_HOSTS:
        raise Refused("only documents on 127.0.0.1 are fetched in this lab")
    if not url.path.strip("/"):
        raise Refused("the URL must have a path")
    try:
        with http.stream("GET", client_id, timeout=TIMEOUT_S, follow_redirects=False) as reply:
            if reply.status_code != 200:
                raise Refused(f"fetching it gave HTTP {reply.status_code}")
            body = b""
            for chunk in reply.iter_bytes():
                body += chunk
                if len(body) > MAX_BYTES:            # stop reading: never hold a huge document
                    raise Refused("the document is larger than 5 kB")
            return body
    except httpx.HTTPError:
        raise Refused("it could not be fetched") from None


def client_from_metadata(http: httpx.Client, client_id: str) -> OAuthClient:
    """The client described at `client_id`; raises Refused saying why not."""
    try:
        doc = json.loads(_fetch(http, client_id))
    except ValueError:
        raise Refused("the document is not JSON") from None
    if not isinstance(doc, dict):
        raise Refused("the document is not a JSON object")
    if doc.get("client_id") != client_id:
        raise Refused("the document's client_id is not its own URL")   # it may only describe itself
    redirect_uris = doc.get("redirect_uris")
    if not isinstance(redirect_uris, list) or not redirect_uris or \
            not all(isinstance(u, str) and u for u in redirect_uris):
        raise Refused("the document lists no redirect_uris")
    return OAuthClient(client_id, tuple(redirect_uris))


def fetch_client_metadata(http: httpx.Client, client_id: str) -> OAuthClient | None:
    """The client described at `client_id`, or None if anything about it is wrong."""
    try:
        return client_from_metadata(http, client_id)
    except Refused:
        return None
