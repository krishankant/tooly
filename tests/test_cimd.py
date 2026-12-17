"""Client ID Metadata Documents: a client the auth server has never seen identifies itself by a URL,
and the auth server fetches that URL to learn the client's name and redirect URIs."""

import json
import socket
import threading
import time
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import uvicorn
from starlette.applications import Starlette
from starlette.responses import RedirectResponse, Response
from starlette.routing import Route
from starlette.testclient import TestClient

from tooly.auth.cimd import fetch_client_metadata
from tooly.auth.login import obtain_token
from tooly.auth.server import build_auth_app
from tooly.auth.tokens import TokenSigner

KEY = b"k" * 32
ISSUER = "http://auth.test"
STOCK = "http://127.0.0.1:8020/mcp"
CALLBACK = "http://127.0.0.1:7777/callback"


@pytest.fixture(scope="module")
def docs():
    """A web server for metadata documents: path -> (status, body, headers)."""
    pages: dict[str, tuple[int, str, dict]] = {}

    async def page(request):
        status, body, headers = pages.get(request.url.path, (404, "not found", {}))
        if status == 302:
            return RedirectResponse(body, status_code=302)
        return Response(body, status_code=status, media_type=headers.get("type", "application/json"))

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(Starlette(routes=[Route("/{p:path}", page)]),
                                           host="127.0.0.1", port=port, log_level="warning"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.02)
    base = f"http://127.0.0.1:{port}"

    def add(path: str, body, status: int = 200, **headers) -> str:
        pages[path] = (status, body if isinstance(body, str) else json.dumps(body), headers)
        return base + path

    add.base = base
    yield add
    server.should_exit = True


def document(url: str, **changes) -> dict:
    return {"client_id": url, "client_name": "Stranger's agent", "redirect_uris": [CALLBACK], **changes}


@pytest.fixture
def auth():
    with httpx.Client() as fetcher:
        yield TestClient(build_auth_app(TokenSigner(KEY), ISSUER, [STOCK], http=fetcher),
                         base_url=ISSUER, follow_redirects=False)


def test_good_document_allows_login(docs, auth):
    url = docs.base + "/agents/stranger.json"
    docs("/agents/stranger.json", document(url))
    token = obtain_token(auth, ISSUER, "ana", STOCK, "orders:read", client_id=url, redirect_uri=CALLBACK)
    assert TokenSigner(KEY).verify(token, time.time()).subject == "ana"


def test_metadata_advertises_cimd(auth):
    assert auth.get("/.well-known/oauth-authorization-server").json()["client_id_metadata_document_supported"] is True


def bad_cases(docs):
    b = docs.base
    return {
        "unreachable": "http://127.0.0.1:9/client.json",
        "missing (404)": b + "/missing.json",
        "redirects elsewhere": docs("/moved.json", b + "/agents/elsewhere.json", status=302),
        "not JSON": docs("/text.json", "hello", type="text/plain"),
        "a JSON array": docs("/array.json", "[]"),
        "a JSON string": docs("/string.json", '"client"'),
        "larger than 5 kB": docs("/big.json", document(b + "/big.json", padding="x" * 6000)),
        "client_id differs from URL": docs("/liar.json", document(b + "/someone-else.json")),
        "no redirect_uris": docs("/noredirect.json", document(b + "/noredirect.json", redirect_uris=[])),
        "host not 127.0.0.1": "http://example.com/client.json",
        "cloud metadata address": "http://169.254.169.254/latest/meta-data/",
        "localhost by name": b.replace("127.0.0.1", "localhost") + "/agents/stranger.json",
        "file scheme": "file:///etc/passwd",
        "ftp scheme": "ftp://127.0.0.1/client.json",
    }


CASES = ["unreachable", "missing (404)", "redirects elsewhere", "not JSON", "a JSON array", "a JSON string",
         "larger than 5 kB", "client_id differs from URL", "no redirect_uris", "host not 127.0.0.1",
         "cloud metadata address", "localhost by name", "file scheme", "ftp scheme"]


@pytest.mark.parametrize("case", CASES)
def test_bad_documents_are_400(docs, auth, case):
    url = bad_cases(docs)[case]
    with httpx.Client() as fetcher:
        assert fetch_client_metadata(fetcher, url) is None
    reply = auth.get("/authorize", params={
        "response_type": "code", "client_id": url, "redirect_uri": CALLBACK, "code_challenge": "x" * 43,
        "code_challenge_method": "S256", "scope": "orders:read", "resource": STOCK, "login_as": "ana"})
    assert reply.status_code == 400 and reply.json()["error"] == "invalid_client"
    assert "location" not in reply.headers


def test_redirect_uri_not_listed_is_400(docs, auth):
    url = docs("/listed.json", document(docs.base + "/listed.json"))
    reply = auth.get("/authorize", params={
        "response_type": "code", "client_id": url, "redirect_uri": "http://127.0.0.1:6666/steal",
        "code_challenge": "x" * 43, "code_challenge_method": "S256", "scope": "orders:read",
        "resource": STOCK, "login_as": "ana"})
    assert reply.status_code == 400 and reply.json()["error"] == "invalid_request"
    assert "location" not in reply.headers


def test_registered_clients_still_work(auth):
    token = obtain_token(auth, ISSUER, "ana", STOCK, "orders:read")
    assert TokenSigner(KEY).verify(token, time.time()).subject == "ana"


@pytest.mark.parametrize("case, reason", [
    ("client_id differs from URL", "the document's client_id is not its own URL"),
    ("larger than 5 kB", "the document is larger than 5 kB"),
    ("cloud metadata address", "only documents on 127.0.0.1 are fetched in this lab"),
    ("missing (404)", "fetching it gave HTTP 404"),
    ("not JSON", "the document is not JSON"),
])
def test_refusal_says_why(docs, auth, case, reason):
    reply = auth.get("/authorize", params={
        "response_type": "code", "client_id": bad_cases(docs)[case], "redirect_uri": CALLBACK,
        "code_challenge": "x" * 43, "code_challenge_method": "S256", "scope": "orders:read",
        "resource": STOCK, "login_as": "ana"})
    assert reply.json()["error_description"] == f"client metadata document refused: {reason}"
