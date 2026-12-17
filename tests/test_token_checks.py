import time

import httpx
import pytest

from tooly.auth.verifier import AuthConfig
from tooly.auth.tokens import TokenSigner, signing_key
from tooly.servers import docs, orders

pytestmark = pytest.mark.anyio
ISSUER = "http://127.0.0.1:8000"


def call(url: str, token: str | None) -> httpx.Response:
    meta = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
            "io.modelcontextprotocol/clientInfo": {"name": "t", "version": "1"},
            "io.modelcontextprotocol/clientCapabilities": {}}
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "lookup_order", "arguments": {"order_id": "K-1001"}, "_meta": meta}}
    headers = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2026-07-28",
               "Mcp-Method": "tools/call", "Mcp-Name": "lookup_order"}
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    return httpx.post(url, json=body, headers=headers)


@pytest.fixture
def setup(monkeypatch, tmp_path, http_url):
    monkeypatch.setenv("TOOLY_VAR", str(tmp_path))
    url = http_url(lambda u: orders.build(auth=AuthConfig(ISSUER, u, ["orders:read"])))
    return url, TokenSigner(signing_key())


def assert_refused(reply, status=401):
    assert reply.status_code == status, reply.text
    assert "resource_metadata=" in reply.headers["www-authenticate"]


def test_good_token_is_accepted(setup):
    url, signer = setup
    reply = call(url, signer.issue("ana", ["orders:read"], url, 900, time.time(), issuer=ISSUER))
    assert reply.status_code == 200 and "K-1001" in reply.text


def test_no_token(setup):
    assert_refused(call(setup[0], None))


def test_garbage_token(setup):
    assert_refused(call(setup[0], "not-a-token"))


def test_non_ascii_token_is_401_not_500(setup):
    headers = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2026-07-28",
               "Mcp-Method": "tools/call", "Mcp-Name": "lookup_order",
               "Authorization": "Bearer a.b.\u00e9".encode("utf-8")}
    reply = httpx.post(setup[0], json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {}},
                       headers=headers)
    assert_refused(reply)


def test_bad_signature(setup):
    url, _ = setup
    assert_refused(call(url, TokenSigner(b"x" * 32).issue("ana", ["orders:read"], url, 900, time.time(), issuer=ISSUER)))


def test_expired_token(setup):
    url, signer = setup
    assert_refused(call(url, signer.issue("ana", ["orders:read"], url, 60, time.time() - 3600, issuer=ISSUER)))


def test_token_for_another_server(setup):
    url, signer = setup
    assert_refused(call(url, signer.issue("ana", ["orders:read"], "http://127.0.0.1:8002/mcp", 900, time.time(), issuer=ISSUER)))


def test_token_missing_required_scope(setup):
    url, signer = setup
    assert_refused(call(url, signer.issue("ana", ["tickets:read"], url, 900, time.time(), issuer=ISSUER)), status=403)


def test_orders_token_refused_by_docs_server(monkeypatch, tmp_path, http_url):
    monkeypatch.setenv("TOOLY_VAR", str(tmp_path))
    orders_url = http_url(lambda u: orders.build(auth=AuthConfig(ISSUER, u, ["orders:read"])))
    docs_url = http_url(lambda u: docs.build(auth=AuthConfig(ISSUER, u, [])))
    token = TokenSigner(signing_key()).issue("ana", ["orders:read"], orders_url, 900, time.time(), issuer=ISSUER)
    assert_refused(call(docs_url, token))


def test_protected_resource_metadata(setup):
    url, _ = setup
    meta = httpx.get(url.replace("/mcp", "/.well-known/oauth-protected-resource/mcp")).json()
    assert meta["resource"] == url
    assert [a.rstrip("/") for a in meta["authorization_servers"]] == [ISSUER]


def test_token_from_another_issuer(setup):
    url, signer = setup
    token = signer.issue("ana", ["orders:read"], url, 900, time.time(), issuer="http://127.0.0.1:8009")
    assert_refused(call(url, token))


async def test_http_client_params_sends_the_token(setup):
    from mcp import Client

    from tooly.agent.mcp_tools import http_client_params

    url, signer = setup
    token = signer.issue("ana", ["orders:read"], url, 900, time.time(), issuer=ISSUER)
    async with Client(http_client_params(url, token)) as client:
        result = await client.call_tool("lookup_order", {"order_id": "K-1001"})
    assert not result.is_error
