import pytest
from mcp import Client

from tooly.servers.orders import server

pytestmark = pytest.mark.anyio


def text(result) -> str:
    return "".join(block.text for block in result.content if block.type == "text")


async def test_lists_lookup_order_with_schema():
    async with Client(server) as client:
        tools = {t.name: t for t in (await client.list_tools()).tools}
    assert "lookup_order" in tools
    assert tools["lookup_order"].input_schema["required"] == ["order_id"]
    assert "K-1001" in tools["lookup_order"].description


async def test_lookup_known_order():
    async with Client(server) as client:
        result = await client.call_tool("lookup_order", {"order_id": "K-1001"})
    assert not result.is_error
    assert "K-1001" in text(result) and "delivered" in text(result)


async def test_unknown_order_is_error_with_hint():
    async with Client(server) as client:
        result = await client.call_tool("lookup_order", {"order_id": "K-9999"})
    assert result.is_error
    assert "no order K-9999" in text(result) and "K-1001" in text(result)
