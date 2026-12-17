import anyio
import httpx
import pytest
from mcp import Client

from tooly.cli import build_parser
from tooly.servers import orders

pytestmark = pytest.mark.anyio

META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "1"},
        "io.modelcontextprotocol/clientCapabilities": {}}


def text(result) -> str:
    return "\n".join(b.text for b in result.content if b.type == "text")


async def test_tools_call_over_http(http_url):
    async with Client(http_url(orders.build())) as client:
        result = await client.call_tool("lookup_order", {"order_id": "K-1001"})
    assert not result.is_error
    assert "delivered" in text(result)


async def test_two_clients_concurrently(http_url):
    url = http_url(orders.build())
    seen: dict[str, list[str]] = {"a": [], "b": []}

    async def worker(name: str, order_id: str):
        async with Client(url) as client:
            for _ in range(5):
                seen[name].append(text(await client.call_tool("lookup_order", {"order_id": order_id})))

    async with anyio.create_task_group() as tg:
        tg.start_soon(worker, "a", "K-1001")
        tg.start_soon(worker, "b", "K-1002")
    assert len(seen["a"]) == len(seen["b"]) == 5
    assert all(t.startswith("K-1001") for t in seen["a"])
    assert all(t.startswith("K-1002") for t in seen["b"])


async def test_legacy_client_reads_over_http(http_url):
    url = http_url(orders.build())
    async with Client(url) as modern, Client(url, mode="legacy") as legacy:
        modern_names = [t.name for t in (await modern.list_tools()).tools]
        legacy_names = [t.name for t in (await legacy.list_tools()).tools]
    assert legacy_names == modern_names


async def test_raw_post_without_mcp_method_header_is_400(http_url):
    url = http_url(orders.build())
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"_meta": META}}
    headers = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2026-07-28"}
    async with httpx.AsyncClient() as http:
        reply = await http.post(url, json=body, headers=headers)
    assert reply.status_code == 400
    assert reply.json()["error"]["code"] == -32020


def test_serve_cli_parses():
    args = build_parser().parse_args(["serve", "orders", "--port", "8123"])
    assert args.port == 8123 and args.name == "orders"


def test_ask_accepts_url():
    args = build_parser().parse_args(["ask", "q", "--url", "http://127.0.0.1:8001/mcp"])
    assert args.url == ["http://127.0.0.1:8001/mcp"]


async def test_http_client_params_connects(http_url):
    from tooly.agent.mcp_tools import McpToolSet, http_client_params

    async with Client(http_client_params(http_url(orders.build()))) as client:
        names = [s.name for s in await McpToolSet(client).specs()]
    assert names == ["lookup_order", "list_orders", "issue_refund"]


async def test_foreign_origin_is_403(http_url):
    """The spec: servers MUST validate Origin, to stop websites reaching local servers (DNS rebinding)."""
    url = http_url(orders.build())
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {"_meta": META}}
    headers = {"Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2026-07-28",
               "Mcp-Method": "tools/list"}
    async with httpx.AsyncClient() as http:
        foreign = await http.post(url, json=body, headers={**headers, "Origin": "http://evil.example"})
        local = await http.post(url, json=body, headers={**headers, "Origin": "http://127.0.0.1:8001"})
        none = await http.post(url, json=body, headers=headers)
    assert foreign.status_code == 403
    assert local.status_code == 200 and none.status_code == 200
