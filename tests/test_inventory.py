import pytest
from mcp import Client

from tooly.servers import inventory

pytestmark = pytest.mark.anyio


def text(result) -> str:
    return "\n".join(b.text for b in result.content if b.type == "text")


async def test_search_finds_by_name_and_sku():
    async with Client(inventory.build()) as c:
        by_name = await c.call_tool("search", {"text": "ridge"})
        by_sku = await c.call_tool("search", {"text": "pak-tal"})
    assert "TEN-RDG2" in text(by_name) and "Ridge 2 tent" in text(by_name)
    assert "Talus 45 backpack" in text(by_sku)


async def test_stock_level_unknown_sku_is_tool_error():
    async with Client(inventory.build()) as c:
        known = await c.call_tool("stock_level", {"sku": "ten-rdg2"})
        unknown = await c.call_tool("stock_level", {"sku": "NOPE-1"})
    assert not known.is_error and "4 in stock" in text(known)
    assert unknown.is_error and "no item NOPE-1" in text(unknown)
